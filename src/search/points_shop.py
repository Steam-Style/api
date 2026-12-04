"""
What the Points Shop itself says about each app with items, read once a day from Steam's public loyalty API: which apps
are Steam's own events, and the official artwork the shop shows at the top of an app's page.
"""

import logging
import threading
import time

import httpx

ELIGIBLE_APPS_URL = "https://api.steampowered.com/ILoyaltyRewardsService/GetEligibleApps/v1/"
ARTWORK_URL = "https://shared.fastly.steamstatic.com/community_assets/images/items/{app_id}/{file}"
REFRESH_SECONDS = 86400
TIMEOUT_SECONDS = 30

logger = logging.getLogger(__name__)


class PointsShopApps:
    """
    The apps the Points Shop lists, kept in memory and read again once a day. Keeps the last answer when Steam can't be
    asked, so a failed request doesn't forget the events or their artwork.
    """

    def __init__(self, refresh_seconds: int = REFRESH_SECONDS) -> None:
        self.refresh_seconds = refresh_seconds
        self.events: frozenset[int] = frozenset()
        self.artwork: dict[int, str] = {}
        self.refreshed_at: float | None = None
        self.refreshing = threading.Lock()

    def refresh(self) -> None:
        """
        Reads the shop's apps again, keeping the old ones when Steam doesn't answer with any.
        """
        try:
            response = httpx.get(ELIGIBLE_APPS_URL, timeout=TIMEOUT_SECONDS)
            response.raise_for_status()
            apps = (response.json().get("response") or {}).get("apps") or []
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Could not read the Points Shop's apps: %s", error)
            self.refreshed_at = time.monotonic()
            return

        self.refreshed_at = time.monotonic()
        if not apps:
            logger.warning("The Points Shop listed no apps, keeping the last list")
            return
        self.events = frozenset(int(app["appid"]) for app in apps if app.get("event_app") and app.get("appid"))
        self.artwork = {
            int(app["appid"]): ARTWORK_URL.format(app_id=int(app["appid"]), file=app["hero_carousel_image"])
            for app in apps
            if app.get("appid") and app.get("hero_carousel_image")
        }
        logger.info(
            "Loaded %d Points Shop apps, %d events and %d with artwork", len(apps), len(self.events), len(self.artwork))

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

    def event_ids(self) -> frozenset[int]:
        """
        The apps the shop marks as Steam's own events.
        """
        self.refresh_in_background()
        return self.events

    def artwork_for(self, app_id: int) -> str | None:
        """
        The official artwork the shop shows for an app, null for the many apps without any.
        """
        self.refresh_in_background()
        return self.artwork.get(app_id)
