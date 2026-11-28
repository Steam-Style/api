"""
The Points Shop's popular order, kept in memory and fetched from Steam again each day. It isn't stored with the items,
because Qdrant rewrites an item whole, vectors and all, whenever its payload changes, and most items move in the order
every day. Each day's order is saved to the popularity history instead.
"""

import logging
import threading
import time
from array import array
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx
from qdrant_client import QdrantClient, models

from search.history import PopularityHistory

QUERY_REWARD_ITEMS_URL = "https://api.steampowered.com/ILoyaltyRewardsService/QueryRewardItems/v1"
PAGE_SIZE = 1000
TIMEOUT_SECONDS = 30
CHECK_SECONDS = 600
MIN_COVERAGE = 0.99
IDS_PAGE_SIZE = 10_000
SORTED_CACHE_SECONDS = 600
SORTED_CACHE_SIZE = 32

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PopularSnapshot:
    """
    The popular order at one moment: each item's place among every item, and among the items of its category, 1 being
    the most popular.
    """

    ranks: dict[int, int]
    category_ranks: dict[int, int]


def today() -> date:
    return datetime.now(UTC).date()


def fetch_popular_order(client: httpx.Client) -> PopularSnapshot | None:
    """
    Walks every page of the Points Shop in the order of its own "Popular" rows, most popular first. Leaving out
    sort_descending gives the opposite order. The order is the same for every category, so one place per item works
    with any filter, and an item's place in its category is its place among the items of its class.

    Returns:
        PopularSnapshot | None: The places, None when the listing was cut short.
    """
    ranks: dict[int, int] = {}
    category_ranks: dict[int, int] = {}
    in_category: dict[int, int] = {}
    cursor: str | None = None
    total_count: int | None = None

    while True:
        params: dict[str, str | int] = {
            "count": PAGE_SIZE,
            "include_direct_purchase_disabled": "true",
            "sort": 2,
            "sort_descending": "false",
        }
        if cursor:
            params["cursor"] = cursor
        response = client.get(QUERY_REWARD_ITEMS_URL, params=params)
        response.raise_for_status()
        data = response.json().get("response", {})
        definitions = data.get("definitions", [])
        total_count = data.get("total_count", total_count)

        for definition in definitions:
            if definition.get("defid") is None or int(definition["defid"]) in ranks:
                continue
            item_id = int(definition["defid"])
            item_class = int(definition.get("community_item_class") or 0)
            in_category[item_class] = in_category.get(item_class, 0) + 1
            ranks[item_id] = len(ranks) + 1
            category_ranks[item_id] = in_category[item_class]

        if not definitions or data.get("next_cursor") in (None, cursor):
            break
        cursor = data["next_cursor"]

    if not total_count or len(ranks) < total_count * MIN_COVERAGE:
        logger.warning("The popular order had %d of %s items", len(ranks), total_count)
        return None
    return PopularSnapshot(ranks, category_ranks)


class PopularOrder:
    """
    Where each item stands in the Points Shop's popular order, and the items of a search sorted by it. Items Steam
    doesn't list, which are no longer sold, come after every listed item, by ID. The sorted items of a search are kept
    for a few minutes, so paging through them doesn't read them again.
    """

    def __init__(self, client: QdrantClient, collection_name: str, history: PopularityHistory) -> None:
        self.client = client
        self.collection_name = collection_name
        self.history = history
        self.http = httpx.Client(timeout=TIMEOUT_SECONDS)
        self.ranks: dict[int, int] = {}
        self.fetched_day: date | None = None
        self.started = False
        self.starting = threading.Lock()
        self.sorted: dict[tuple[str, bool], tuple[float, array]] = {}
        self.sorted_lock = threading.Lock()

    @property
    def ready(self) -> bool:
        return bool(self.ranks)

    def refresh(self) -> None:
        """
        Fetches the popular order again and saves it as the order of the day the fetch started, keeping the old order
        when it can't be fetched.
        """
        day = today()
        try:
            snapshot = fetch_popular_order(self.http)
        except (httpx.HTTPError, ValueError):
            logger.exception("Could not fetch the popular order")
            return

        if snapshot is None:
            return

        self.ranks = snapshot.ranks
        self.fetched_day = day
        with self.sorted_lock:
            self.sorted.clear()
        logger.info("Loaded the popular order of %d items", len(snapshot.ranks))
        self.history.save(day, snapshot.ranks, snapshot.category_ranks)

    def start(self) -> None:
        """
        Starts fetching the order in the background, right away and then once each day (UTC), shortly after midnight.
        A failed fetch is tried again a few minutes later.
        """
        with self.starting:
            if self.started:
                return
            self.started = True
        threading.Thread(target=self._keep_fresh, daemon=True).start()

    def _keep_fresh(self) -> None:
        while True:
            try:
                if self.fetched_day != today():
                    self.refresh()
            except Exception:
                logger.exception("Could not refresh the popular order")
            time.sleep(CHECK_SECONDS)

    def page(self, query_filter: models.Filter, offset: int, limit: int, least_popular: bool) -> list[int]:
        """
        The IDs of a page of the items that pass the filters, most popular first, or least popular first.
        """
        return list(self._sorted_ids(query_filter, least_popular)[offset:offset + limit])

    def _sorted_ids(self, query_filter: models.Filter, least_popular: bool) -> array:
        key = (query_filter.model_dump_json(), least_popular)
        now = time.monotonic()
        with self.sorted_lock:
            kept = self.sorted.get(key)
            if kept is not None and now - kept[0] < SORTED_CACHE_SECONDS:
                return kept[1]

        ranks = self.ranks
        after_listed = len(ranks) + 1
        item_ids = sorted(
            self._matching_ids(query_filter),
            key=lambda item_id: (ranks.get(item_id, after_listed), item_id),
            reverse=least_popular,
        )
        found = array("q", item_ids)

        with self.sorted_lock:
            self.sorted.pop(key, None)
            self.sorted[key] = (now, found)
            while len(self.sorted) > SORTED_CACHE_SIZE:
                self.sorted.pop(next(iter(self.sorted)))
        return found

    def _matching_ids(self, query_filter: models.Filter) -> list[int]:
        item_ids: list[int] = []
        offset: models.ExtendedPointId | None = None

        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=query_filter,
                limit=IDS_PAGE_SIZE,
                offset=offset,
                with_payload=False,
                with_vectors=False,
            )
            item_ids.extend(int(point.id) for point in points)
            if offset is None:
                return item_ids
