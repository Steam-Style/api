"""
Which apps Steam marks as adult, read from the apps collection the ingestion keeps, so their items can be left out of
searches without writing anything to the items.
"""

import logging
import threading
import time

from qdrant_client import QdrantClient

ADULT_DESCRIPTORS = frozenset({3, 4})
REFRESH_SECONDS = 3600
PAGE_SIZE = 5000

logger = logging.getLogger(__name__)


class AdultApps:
    """
    The apps whose Steam content descriptors include Adult Only Sexual Content (3) or Frequent Nudity or Sexual Content
    (4). Some Nudity or Sexual Content (1), Frequent Violence or Gore (2) and General Mature Content (5) don't count, so
    games like Cyberpunk 2077 stay. Kept in memory and read again every hour, and empty until the ingestion has filled
    the apps collection.
    """

    def __init__(self, client: QdrantClient, collection_name: str, refresh_seconds: int = REFRESH_SECONDS) -> None:
        self.client = client
        self.collection_name = collection_name
        self.refresh_seconds = refresh_seconds
        self.ids: frozenset[int] = frozenset()
        self.refreshed_at: float | None = None
        self.refreshing = threading.Lock()

    def refresh(self) -> None:
        """
        Reads the content descriptors of every app again, keeping the old ones when they can't be read.
        """
        ids: set[int] = set()
        offset = None

        try:
            if self.client.collection_exists(collection_name=self.collection_name):
                while True:
                    points, offset = self.client.scroll(
                        collection_name=self.collection_name,
                        limit=PAGE_SIZE,
                        offset=offset,
                        with_payload=["content_descriptors"],
                        with_vectors=False,
                    )
                    for point in points:
                        if ADULT_DESCRIPTORS.intersection((point.payload or {}).get("content_descriptors") or []):
                            ids.add(int(point.id))
                    if offset is None:
                        break
        except Exception:
            logger.exception("Could not read the adult apps")
            return

        self.ids = frozenset(ids)
        self.refreshed_at = time.monotonic()
        logger.info("Loaded %d adult apps", len(ids))

    def refresh_in_background(self) -> None:
        """
        Starts reading the apps again when they're older than the refresh interval, without waiting for it.
        """
        if self.refreshed_at is not None and time.monotonic() - self.refreshed_at < self.refresh_seconds:
            return
        if not self.refreshing.acquire(blocking=False):
            return

        def run() -> None:
            try:
                self.refresh()
            finally:
                self.refreshing.release()

        threading.Thread(target=run, daemon=True).start()

    def get(self) -> frozenset[int]:
        """
        The adult apps, starting a refresh in the background when they're due for one.
        """
        self.refresh_in_background()
        return self.ids
