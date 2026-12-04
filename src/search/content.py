"""
Sets of apps read from the apps collection the ingestion keeps: the ones Steam marks as adult, so their items can be left
out of searches, and Steam's own sales and events, whose items anyone can buy, with the titled artwork found for them
and the day they started when it was set. Nothing is written to the items.
"""

import logging
import threading
import time
from typing import Any

from qdrant_client import QdrantClient

ADULT_DESCRIPTORS = frozenset({3, 4})
EVENT_APP_TYPE = "Config"
REFRESH_SECONDS = 3600
PAGE_SIZE = 5000

logger = logging.getLogger(__name__)


class AppSet:
    """
    The IDs of the apps whose stored details match `picks`. Kept in memory and read again every hour, and empty until
    the ingestion has filled the apps collection.
    """

    fields: tuple[str, ...] = ()
    name = "apps"

    def __init__(self, client: QdrantClient, collection_name: str, refresh_seconds: int = REFRESH_SECONDS) -> None:
        self.client = client
        self.collection_name = collection_name
        self.refresh_seconds = refresh_seconds
        self.ids: frozenset[int] = frozenset()
        self.refreshed_at: float | None = None
        self.refreshing = threading.Lock()

    def picks(self, payload: dict[str, Any]) -> bool:
        """
        Whether an app with these stored details belongs in the set.
        """
        raise NotImplementedError

    def loaded(self, picked: dict[int, dict[str, Any]]) -> None:
        """
        Keeps more of what was read than the IDs, given the stored details of every app in the set.
        """

    def refresh(self) -> None:
        """
        Reads every app again, keeping the old set when they can't be read.
        """
        picked: dict[int, dict[str, Any]] = {}
        offset = None

        try:
            if self.client.collection_exists(collection_name=self.collection_name):
                while True:
                    points, offset = self.client.scroll(
                        collection_name=self.collection_name,
                        limit=PAGE_SIZE,
                        offset=offset,
                        with_payload=list(self.fields),
                        with_vectors=False,
                    )
                    for point in points:
                        if self.picks(point.payload or {}):
                            picked[int(point.id)] = point.payload or {}
                    if offset is None:
                        break
        except Exception:
            logger.exception("Could not read the %s", self.name)
            return

        self.ids = frozenset(picked)
        self.loaded(picked)
        self.refreshed_at = time.monotonic()
        logger.info("Loaded %d %s", len(picked), self.name)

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
        The apps in the set, starting a refresh in the background when they're due for one.
        """
        self.refresh_in_background()
        return self.ids


class AdultApps(AppSet):
    """
    The apps whose Steam content descriptors include Adult Only Sexual Content (3) or Frequent Nudity or Sexual Content
    (4). Some Nudity or Sexual Content (1), Frequent Violence or Gore (2) and General Mature Content (5) don't count, so
    games like Cyberpunk 2077 stay.
    """

    fields = ("content_descriptors",)
    name = "adult apps"

    def picks(self, payload: dict[str, Any]) -> bool:
        return bool(ADULT_DESCRIPTORS.intersection(payload.get("content_descriptors") or []))


class EventApps(AppSet):
    """
    Steam's own sales and events, like the Summer Sale or the Steam Awards, which Steam lists as apps of type Config.
    Nobody can own one, so their items are sold to everyone, even the static backgrounds and emoticons that otherwise
    need the game. Events also have the titled artwork the ingestion found for them: a seasonal sale's from the front
    page while it was on, and a fest's or the Steam Awards' from their own page. Some past events also have the day
    they started, for those whose items don't tell it.
    """

    fields = ("type", "share_image", "started_on")
    name = "event apps"

    def __init__(self, client: QdrantClient, collection_name: str, refresh_seconds: int = REFRESH_SECONDS) -> None:
        super().__init__(client, collection_name, refresh_seconds)
        self.share_images: dict[int, str] = {}
        self.start_days: dict[int, str] = {}

    def picks(self, payload: dict[str, Any]) -> bool:
        return payload.get("type") == EVENT_APP_TYPE

    def loaded(self, picked: dict[int, dict[str, Any]]) -> None:
        self.share_images = {
            app_id: payload["share_image"] for app_id, payload in picked.items() if payload.get("share_image")
        }
        self.start_days = {
            app_id: payload["started_on"] for app_id, payload in picked.items() if payload.get("started_on")
        }

    def share_image_for(self, app_id: int) -> str | None:
        """
        The titled artwork of an event, null when the ingestion found none.
        """
        self.refresh_in_background()
        return self.share_images.get(app_id)

    def started_on_for(self, app_id: int) -> str | None:
        """
        The day an event started, like "2024-06-27", null when it wasn't set.
        """
        self.refresh_in_background()
        return self.start_days.get(app_id)
