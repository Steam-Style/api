"""
The fields every filter reads, for every item, kept in memory: app, category, flags and price. Browsing in popular order
and counting answer from here instead of asking Qdrant for every matching item, which took seconds for a big category.
The table is read again every few minutes. Filters it can't answer, and anything before the first read, go to Qdrant.
"""

import logging
import threading
import time
from array import array
from dataclasses import dataclass
from typing import Any

import numpy as np
from qdrant_client import QdrantClient, models

PAGE_SIZE = 10_000
REFRESH_SECONDS = 300
RETRY_SECONDS = 60

FLAG = "flag"
NUMBER = "number"
FIELDS: dict[str, str | type] = {
    "app.id": int,
    "item.category": str,
    "item.point_cost": NUMBER,
    "item.animated": FLAG,
    "item.tiled": FLAG,
    "item.transparent": FLAG,
    "item.sold_separately": FLAG,
    "item.available": FLAG,
}
UNSUPPORTED_FIELD_PARTS = ("geo_bounding_box", "geo_radius", "geo_polygon", "values_count", "is_empty", "is_null")

logger = logging.getLogger(__name__)


def _path(payload: dict[str, Any], key: str) -> Any:
    node: Any = payload
    for part in key.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(part)
    return node


def _fits(kind: str | type, value: Any) -> bool:
    """
    Whether a value is of the type a field keeps. Only flags take booleans, though Python counts them as numbers.
    """
    if kind == FLAG:
        return isinstance(value, bool)
    if kind == NUMBER:
        kind = int
    return isinstance(kind, type) and isinstance(value, kind) and not isinstance(value, bool)


def _parts(conditions: Any) -> list[Any]:
    if conditions is None:
        return []
    return list(conditions) if isinstance(conditions, list) else [conditions]


@dataclass(frozen=True)
class Items:
    """
    Every item's fields at one moment, a row per item. Flags are 1 or 0 and prices are numbers, with NaN for a missing
    field, which no condition matches, the same as Qdrant. Apps and categories, the fields given a type in FIELDS, are
    numbered in `codes`, with -1 for a missing one, so a list of hundreds of apps is one lookup per item.
    """

    ids: np.ndarray
    columns: dict[str, np.ndarray]
    codes: dict[str, dict[int | str, int]]

    def __len__(self) -> int:
        return len(self.ids)

    def rows(self, condition: Any) -> np.ndarray | None:
        """
        Which items pass a Qdrant filter or condition, None when it uses something the table doesn't keep.
        """
        if isinstance(condition, models.Filter):
            return self._filter(condition)
        if isinstance(condition, models.HasIdCondition):
            try:
                wanted = np.array([int(item_id) for item_id in condition.has_id], dtype=np.int64)
            except (TypeError, ValueError):
                return None
            return np.isin(self.ids, wanted)
        if isinstance(condition, models.FieldCondition):
            return self._field(condition)
        return None

    def _filter(self, query_filter: models.Filter) -> np.ndarray | None:
        if query_filter.min_should is not None:
            return None
        passing = np.ones(len(self), dtype=bool)

        for condition in _parts(query_filter.must):
            rows = self.rows(condition)
            if rows is None:
                return None
            passing &= rows

        should = _parts(query_filter.should)
        if should:
            any_of = np.zeros(len(self), dtype=bool)
            for condition in should:
                rows = self.rows(condition)
                if rows is None:
                    return None
                any_of |= rows
            passing &= any_of

        for condition in _parts(query_filter.must_not):
            rows = self.rows(condition)
            if rows is None:
                return None
            passing &= ~rows

        return passing

    def _field(self, condition: models.FieldCondition) -> np.ndarray | None:
        kind = FIELDS.get(condition.key)
        if kind is None or any(getattr(condition, part, None) is not None for part in UNSUPPORTED_FIELD_PARTS):
            return None
        if (condition.match is None) == (condition.range is None):
            return None
        column = self.columns[condition.key]

        if isinstance(kind, type):
            if isinstance(condition.match, models.MatchValue):
                wanted = [condition.match.value]
            elif isinstance(condition.match, models.MatchAny):
                wanted = list(condition.match.any)
            else:
                return None
            if not all(_fits(kind, value) for value in wanted):
                return None
            codes = self.codes[condition.key]
            lookup = np.zeros(len(codes) + 1, dtype=bool)
            lookup[np.array([codes[value] for value in wanted if value in codes], dtype=np.intp)] = True
            return lookup[column]

        if isinstance(condition.match, models.MatchValue):
            value = condition.match.value
            return column == float(value) if _fits(kind, value) else None
        if isinstance(condition.match, models.MatchAny):
            values = list(condition.match.any)
            if not all(_fits(kind, value) for value in values):
                return None
            return np.isin(column, np.array(values, dtype=np.float64))
        if isinstance(condition.range, models.Range) and kind == NUMBER:
            passing = ~np.isnan(column)
            for bound, compare in (("lt", np.less), ("gt", np.greater), ("lte", np.less_equal), ("gte", np.greater_equal)):
                limit = getattr(condition.range, bound)
                if limit is not None:
                    passing &= compare(column, float(limit))
            return passing
        return None


def read_items(client: QdrantClient, collection_name: str) -> Items:
    """
    Reads the fields of every item, page by page, into compact arrays rather than lists of Python numbers.
    """
    codes: dict[str, dict[int | str, int]] = {key: {} for key, kind in FIELDS.items() if isinstance(kind, type)}
    ids = array("q")
    columns = {key: array("i" if key in codes else "d") for key in FIELDS}
    offset: models.ExtendedPointId | None = None

    while True:
        points, offset = client.scroll(
            collection_name=collection_name,
            limit=PAGE_SIZE,
            offset=offset,
            with_payload=list(FIELDS),
            with_vectors=False,
        )
        for point in points:
            payload = point.payload or {}
            ids.append(int(point.id))
            for key, kind in FIELDS.items():
                value = _path(payload, key)
                if not _fits(kind, value):
                    columns[key].append(-1 if isinstance(kind, type) else float("nan"))
                elif isinstance(kind, type):
                    columns[key].append(codes[key].setdefault(value, len(codes[key])))
                else:
                    columns[key].append(float(value))
        if offset is None:
            break

    return Items(
        ids=np.frombuffer(ids, dtype=np.int64),
        columns={
            key: np.frombuffer(values, dtype=np.intc if key in codes else np.float64) for key, values in columns.items()
        },
        codes=codes,
    )


class ItemTable:
    """
    The latest read of every item's fields, None until the first read is done.
    """

    def __init__(self, client: QdrantClient, collection_name: str) -> None:
        self.client = client
        self.collection_name = collection_name
        self.items: Items | None = None
        self.started = False
        self.starting = threading.Lock()

    def start(self) -> None:
        """
        Starts reading the table in the background, right away and then every few minutes. A failed read keeps the
        last table and is tried again sooner.
        """
        with self.starting:
            if self.started:
                return
            self.started = True
        threading.Thread(target=self._keep_fresh, daemon=True).start()

    def _keep_fresh(self) -> None:
        while True:
            try:
                started = time.monotonic()
                self.items = read_items(self.client, self.collection_name)
                logger.info("Read the fields of %d items in %.1fs", len(self.items), time.monotonic() - started)
                time.sleep(REFRESH_SECONDS)
            except Exception:
                logger.exception("Could not read the item table")
                time.sleep(RETRY_SECONDS)

    def rows(self, query_filter: models.Filter) -> tuple[Items, np.ndarray] | None:
        """
        The table and which of its items pass a filter, None when the table can't answer it.
        """
        items = self.items
        rows = items.rows(query_filter) if items is not None else None
        return (items, rows) if items is not None and rows is not None else None

    def count(self, query_filter: models.Filter) -> int | None:
        """
        How many items pass a filter, None when the table can't answer it.
        """
        found = self.rows(query_filter)
        return int(found[1].sum()) if found is not None else None


def ids_in_order(items: Items, ranks: dict[int, int]) -> np.ndarray:
    """
    The table's rows in popular order, most popular first. Items without a place come after every placed item, by ID.
    """
    unplaced = len(ranks) + 1
    places = np.fromiter((ranks.get(item_id, unplaced) for item_id in items.ids.tolist()), dtype=np.int64,
                         count=len(items))
    return np.lexsort((items.ids, places))


def matching_in_order(items: Items, rows: np.ndarray, order: np.ndarray) -> np.ndarray:
    """
    The IDs of the passing items, in the given order of rows.
    """
    return items.ids[order[rows[order]]]
