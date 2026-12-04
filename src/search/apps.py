"""
A summary of every game and event with items in the catalogue: how many items of each kind it has, how many are still
for sale, its first and newest items and which items are its, for pages about one game and lists of them.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

PREVIEW_CATEGORIES = ("profile backgrounds", "game profiles", "mini-profile backgrounds")


@dataclass
class AppSummary:
    """
    One app's items, counted by category.
    """

    id: int
    name: str
    icon: str | None = None
    items: Counter[str] = field(default_factory=Counter)
    for_sale: Counter[str] = field(default_factory=Counter)
    item_ids: list[int] = field(default_factory=list)
    ids_by_category: defaultdict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    first_item_at: str | None = None
    newest_item_at: str | None = None

    def add(self, item_id: int, item: dict[str, Any], timestamps: dict[str, Any]) -> None:
        """
        Counts one more item of the app. The first item is the one that came out first: an item came out when it was
        created or when it went on sale, whichever was earlier. Steam created many items again in December 2024 but
        kept when they first went on sale.
        """
        created_at = timestamps.get("created_at")
        released_at = min((time for time in (created_at, timestamps.get("available_at")) if time), default=None)
        category = item.get("category") or "unknown"
        self.items[category] += 1
        if item.get("available") is not False:
            self.for_sale[category] += 1
        self.item_ids.append(item_id)
        self.ids_by_category[category].append(item_id)
        if released_at and (self.first_item_at is None or released_at < self.first_item_at):
            self.first_item_at = released_at
        if created_at and (self.newest_item_at is None or created_at > self.newest_item_at):
            self.newest_item_at = created_at


def add_to_summaries(summaries: dict[int, AppSummary], item_id: int, payload: dict[str, Any]) -> None:
    """
    Adds one stored item to the summary of its app, starting the summary when it's the app's first item.
    """
    app = payload.get("app") or {}
    app_id, name = app.get("id"), app.get("name")
    if not isinstance(app_id, int) or not name:
        return
    summary = summaries.get(app_id)
    if summary is None:
        summary = summaries[app_id] = AppSummary(id=app_id, name=name, icon=app.get("icon"))
    summary.add(item_id, payload.get("item") or {}, payload.get("timestamps") or {})


def best_ranks(summaries: dict[int, AppSummary], ranks: dict[int, int]) -> dict[int, int]:
    """
    Each app's rank in the popular order, which is the rank of its most popular item. Apps whose items have no rank
    are left out.
    """
    best: dict[int, int] = {}
    for app_id, summary in summaries.items():
        found = [ranks[item_id] for item_id in summary.item_ids if item_id in ranks]
        if found:
            best[app_id] = min(found)
    return best


def preview_item(summary: AppSummary, ranks: dict[int, int]) -> int | None:
    """
    The item that shows what an app's items look like: its most popular background, or game profile or mini-profile
    when it has no background, or else its most popular item.
    """
    for category in PREVIEW_CATEGORIES:
        if summary.ids_by_category.get(category):
            candidates = summary.ids_by_category[category]
            break
    else:
        candidates = summary.item_ids
    if not candidates:
        return None
    return min(candidates, key=lambda item_id: ranks.get(item_id, len(ranks) + 1))
