"""
Each day's popular order, saved to a SQLite file so an item's place can be followed over time. It isn't kept in
Qdrant, because writing to an item there rewrites it whole, and nearly every item moves every day.
"""

import logging
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS days (
    day INTEGER PRIMARY KEY,
    items INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS places (
    item_id INTEGER NOT NULL,
    day INTEGER NOT NULL,
    rank INTEGER NOT NULL,
    category_rank INTEGER NOT NULL,
    PRIMARY KEY (item_id, day)
) WITHOUT ROWID;
"""
TIMEOUT_SECONDS = 30

logger = logging.getLogger(__name__)


def day_key(day: date) -> int:
    """A day as a number like 20261128, which sorts like the dates do"""
    return int(day.strftime("%Y%m%d"))


def key_day(key: int) -> date:
    """The day of a number like 20261128"""
    return date(key // 10000, key // 100 % 100, key % 100)


class PopularityHistory:
    """
    The saved days of the popular order: for each item and day, its place among every item and among the items of its
    category, 1 being the most popular. Nothing is saved when there's no folder for the file, since a file inside the
    container would be lost on the next deploy.
    """

    def __init__(self, path: str | None) -> None:
        self.path = Path(path) if path else None

    def save(self, day: date, ranks: dict[int, int], category_ranks: dict[int, int]) -> bool:
        """
        Saves a day's order, once. Later saves for a day that's already saved, like after a restart, are left out.

        Returns:
            bool: Whether the day was saved now.
        """
        if self.path is None:
            return False
        if not self.path.parent.is_dir():
            logger.warning("Not saving the popular order, %s doesn't exist", self.path.parent)
            return False

        key = day_key(day)
        try:
            with closing(sqlite3.connect(self.path, timeout=TIMEOUT_SECONDS)) as connection:
                connection.execute("PRAGMA journal_mode=WAL")
                connection.executescript(SCHEMA)
                with connection:
                    if connection.execute("SELECT 1 FROM days WHERE day = ?", (key,)).fetchone():
                        return False
                    connection.executemany(
                        "INSERT INTO places (item_id, day, rank, category_rank) VALUES (?, ?, ?, ?)",
                        ((item_id, key, rank, category_ranks[item_id]) for item_id, rank in ranks.items()),
                    )
                    connection.execute("INSERT INTO days (day, items) VALUES (?, ?)", (key, len(ranks)))
        except (sqlite3.Error, OSError):
            logger.exception("Could not save the popular order of %s", day)
            return False

        logger.info("Saved the popular order of %d items for %s", len(ranks), day)
        return True

    def days(self, item_id: int) -> list[tuple[date, int, int]]:
        """
        An item's saved places, oldest day first: the day, its place among every item and among its category. Empty
        when nothing is saved for it, or nothing is saved yet.
        """
        if self.path is None or not self.path.is_file():
            return []

        try:
            with closing(sqlite3.connect(self.path, timeout=TIMEOUT_SECONDS)) as connection:
                rows = connection.execute(
                    "SELECT day, rank, category_rank FROM places WHERE item_id = ? ORDER BY day", (item_id,)
                ).fetchall()
        except sqlite3.Error:
            logger.exception("Could not read the popularity of %d", item_id)
            return []

        return [(key_day(day), rank, category_rank) for day, rank, category_rank in rows]
