"""
The routes for games and Steam's events: one app, a list of them, and the current, upcoming and past events.
"""

import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from litestar import get
from litestar.datastructures import CacheControlHeader
from litestar.exceptions import HTTPException
from litestar.openapi import ResponseSpec
from litestar.params import Parameter

from clients import (
    adult_apps,
    app_index,
    event_app_ids,
    event_apps,
    points_shop_apps,
    popular_order,
    qdrant_client,
    steam_schedule,
)
from config import settings
from schemas import AppList, AppOverview, Error, EventOverview
from search.apps import AppSummary, best_ranks, preview_item
from search.parsing import expand_aliases, words_of

logger = logging.getLogger(__name__)

MAX_QUERY_LENGTH = 100
RECENT_EVENT_DAYS = 14


class RankCache:
    """
    Each app's popularity rank, worked out again only when the app summaries or the popular order change.
    """

    def __init__(self) -> None:
        self.summaries: dict[int, AppSummary] | None = None
        self.ranks: dict[int, int] | None = None
        self.result: dict[int, int] = {}

    def get(self) -> dict[int, int]:
        summaries, ranks = app_index.summaries, popular_order.ranks
        if summaries is not self.summaries or ranks is not self.ranks:
            self.result = best_ranks(summaries, ranks)
            self.summaries, self.ranks = summaries, ranks
        return self.result


rank_cache = RankCache()


def overview(
    summary: AppSummary, adult: frozenset[int], events: frozenset[int], ranks: dict[int, int]
) -> dict[str, Any]:
    """
    The API's shape of an app summary.
    """
    categories = sorted(summary.items, key=lambda category: (-summary.items[category], category))
    return {
        "id": summary.id,
        "name": summary.name,
        "icon": summary.icon,
        "event": summary.id in events,
        "adult": summary.id in adult,
        "items": sum(summary.items.values()),
        "for_sale": sum(summary.for_sale.values()),
        "categories": [
            {"category": category, "items": summary.items[category], "for_sale": summary.for_sale[category]}
            for category in categories
        ],
        "popularity_rank": ranks.get(summary.id),
        "artwork": event_apps.share_image_for(summary.id) or points_shop_apps.artwork_for(summary.id),
        "started_on": started_on(summary) if summary.id in events else None,
        "first_item_at": summary.first_item_at,
        "newest_item_at": summary.newest_item_at,
    }


def started_on(summary: AppSummary) -> str | None:
    """
    The day an event started: the one set for it, or else the day its first item came out.
    """
    return event_apps.started_on_for(summary.id) or (summary.first_item_at or "")[:10] or None


def with_previews(
    apps: list[dict[str, Any]], summaries: dict[int, AppSummary], ranks: dict[int, int]
) -> list[dict[str, Any]]:
    """
    Adds each app's preview item, read from the catalogue in one request. Apps keep a null preview when it can't be
    read.
    """
    wanted = {app["id"]: preview_item(summaries[app["id"]], ranks) for app in apps if app["id"] in summaries}
    ids = sorted({item_id for item_id in wanted.values() if item_id is not None})
    payloads: dict[int, Any] = {}
    if ids:
        try:
            points = qdrant_client.retrieve(
                collection_name=settings.COLLECTION_NAME, ids=ids, with_payload=True, with_vectors=False)
            payloads = {int(point.id): point.payload for point in points}
        except Exception:
            logger.exception("Could not read the preview items")
    for app in apps:
        app["preview"] = payloads.get(wanted.get(app["id"]) or -1)
    return apps


def named_apps(wanted: list[str]) -> set[int]:
    """
    The apps the whole search names the way Explore understands game names: short forms like "cs2", aliases and names
    written without spaces.
    """
    if not wanted:
        return set()
    words, _ = expand_aliases(wanted)
    found = app_index.find(words, set())
    if not found or found[1] - found[0] != len(words):
        return set()
    return {app_id for app_id, _ in found[2]}


def name_matches(name: str, wanted: list[str]) -> bool:
    """
    Whether a name has every searched word as the start of one of its words, like "cyber" for Cyberpunk 2077, or has
    the search with its spaces taken out, like "dyinglight" for Dying Light.
    """
    words = words_of(name)
    return all(any(word.startswith(part) for word in words) for part in wanted) or (
        bool(wanted) and "".join(wanted) in "".join(words))


def current_summaries() -> dict[int, AppSummary]:
    """
    The app summaries, starting a refresh in the background when they're due for one.
    """
    app_index.refresh_in_background()
    return app_index.summaries


@get(
    "/apps",
    tags=["Apps"],
    sync_to_thread=True,
    cache_control=CacheControlHeader(max_age=600, public=True),
    summary="List games and events",
    response_description="A page of games and Steam events",
    description=(
        "Every game and Steam event with items in the Points Shop, with how many items of each kind it has. Made for "
        "lists of games and pages about one game. Items no longer sold count too, under `items` but not `for_sale`."
    ),
)
def list_apps(
    kind: Literal["game", "event"] | None = Parameter(
        default=None, description="`game` for only games, `event` for only Steam's own sales and events"),
    adult: bool | None = Parameter(
        default=None,
        description="`false` to leave out games Steam marks as adult, `true` for only those, left out for all",
    ),
    name_query: str | None = Parameter(
        query="query",
        default=None,
        max_length=MAX_QUERY_LENGTH,
        description="Only apps whose name has all of these words",
    ),
    sort: Literal["popular", "name", "newest"] = Parameter(
        default="popular",
        description=(
            "`popular` by each app's most popular item, `name` alphabetically, `newest` by each app's newest item"
        ),
    ),
    limit: int = Parameter(default=100, ge=1, le=1000, description="Apps per page"),
    offset: int = Parameter(default=0, ge=0, description="How many apps to skip"),
    preview: bool = Parameter(
        default=False,
        description="`true` to also return each app's most popular item, a background where it has one",
    ),
) -> AppList:
    summaries = current_summaries()
    adult_ids, event_ids, ranks = adult_apps.get(), event_app_ids(), rank_cache.get()
    wanted = words_of(name_query or "")
    named = named_apps(wanted)

    found = [
        summary for summary in summaries.values()
        if (kind is None or (summary.id in event_ids) == (kind == "event"))
        and (adult is None or (summary.id in adult_ids) == adult)
        and (summary.id in named or name_matches(summary.name, wanted))
    ]
    if sort == "name":
        found.sort(key=lambda summary: summary.name.lower())
    elif sort == "newest":
        found.sort(key=lambda summary: summary.newest_item_at or "", reverse=True)
    else:
        found.sort(key=lambda summary: (ranks.get(summary.id, len(ranks) + 1), summary.name.lower()))
    if named:
        found.sort(key=lambda summary: summary.id not in named)

    page = [overview(summary, adult_ids, event_ids, ranks) for summary in found[offset:offset + limit]]
    return {"apps": with_previews(page, summaries, ranks) if preview else page, "total": len(found)}


@get(
    "/apps/{app_id:int}",
    tags=["Apps"],
    sync_to_thread=True,
    cache_control=CacheControlHeader(max_age=600, public=True),
    summary="Get a game or event",
    response_description="The game or event with its item counts",
    description="One game or Steam event with items in the Points Shop, by its Steam app ID.",
    responses={404: ResponseSpec(data_container=Error, description="No items from this app")},
)
def get_app(app_id: int) -> AppOverview:
    summaries = current_summaries()
    summary = summaries.get(app_id)
    if summary is None:
        raise HTTPException(status_code=404, detail="No items from this app")
    ranks = rank_cache.get()
    return with_previews([overview(summary, adult_apps.get(), event_app_ids(), ranks)], summaries, ranks)[0]


@get(
    "/events",
    tags=["Apps"],
    sync_to_thread=True,
    cache_control=CacheControlHeader(max_age=600, public=True),
    summary="List Steam's events",
    response_description="Current, upcoming and past events",
    description=(
        "Steam's own sales and events. Upcoming ones come from Steam's published calendar, so they have dates but no "
        "items yet. An event is current while Steam's calendar says it's running, or for two weeks after it gets new "
        "items, which covers events the calendar leaves out. Steam keeps selling most event items after an event "
        "ends, so past events can still have items for sale."
    ),
)
def list_events() -> EventOverview:
    summaries = current_summaries()
    adult_ids, event_ids, ranks = adult_apps.get(), event_app_ids(), rank_cache.get()
    events = sorted(
        (summaries[app_id] for app_id in event_ids if app_id in summaries),
        key=lambda summary: started_on(summary) or "",
        reverse=True,
    )
    now = datetime.now(UTC)
    today = now.date()
    running = {event.name.lower() for event in steam_schedule.running(today)}
    recent = (now - timedelta(days=RECENT_EVENT_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    current = [
        summary for summary in events
        if summary.name.lower() in running or (summary.newest_item_at or "") >= recent
    ]
    shown = with_previews([overview(summary, adult_ids, event_ids, ranks) for summary in events], summaries, ranks)
    by_id = {app["id"]: app for app in shown}
    return {
        "current": [by_id[summary.id] for summary in current],
        "upcoming": [
            {
                "name": event.name,
                "kind": event.kind,
                "starts_on": event.starts_on.isoformat() if event.starts_on else None,
                "ends_on": event.ends_on.isoformat() if event.ends_on else None,
            }
            for event in steam_schedule.upcoming(today)
        ],
        "past": [by_id[summary.id] for summary in events if summary not in current],
    }
