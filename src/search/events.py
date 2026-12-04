"""
Steam's own calendar of upcoming sales and fests, read once a day from its public Steamworks page. The page is made for
developers, so the dates are read from its headings and table and anything that doesn't parse is skipped.
"""

import html
import logging
import re
import threading
import time
from dataclasses import dataclass
from datetime import date, datetime

import httpx

SCHEDULE_URL = "https://partner.steamgames.com/doc/marketing/upcoming_events"
REFRESH_SECONDS = 86400
TIMEOUT_SECONDS = 20

MONTH = (
    r"(?:January|February|March|April|May|June|July|August|September|October|November|December"
    r"|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
)
SEASONAL = re.compile(r"<strong>([^<]*?Sale \d{4})</strong>\s*\|\s*([^<]+)</h2>")
SEASONAL_DATES = re.compile(rf"(\d{{1,2}})\s+({MONTH}),?\s+(\d{{4}})\s*-\s*(\d{{1,2}})\s+({MONTH}),?\s+(\d{{4}})")
FESTS = re.compile(r"<strong>(\d{4}) Fests</strong></h2>\s*<table>(.*?)</table>", re.DOTALL)
FEST_ROW = re.compile(rf"<tr><td>\s*({MONTH})\s+(\d{{1,2}})\s*<br>\s*({MONTH})\s+(\d{{1,2}})\s*</td><td>([^<]+)</td>")
NEXT_FEST = re.compile(r"Next Fest\s*\|\s*([^<|]+?)\s*(\|\s*CANCELLED)?\s*</h2>")
NEXT_FEST_DATES = re.compile(rf"({MONTH})\s+(\d{{1,2}})\s*-\s*(?:({MONTH})\s+)?(\d{{1,2}}),\s*(\d{{4}})")

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SteamEvent:
    """
    A sale or fest on Steam's calendar. Dates are null when Steam hasn't set them yet.
    """

    name: str
    kind: str
    starts_on: date | None
    ends_on: date | None


def parse_day(day: str, month: str, year: str | int) -> date:
    """
    A date from its parts as Steam writes them, with the month spelled out or cut short.
    """
    month = month[:3]
    return datetime.strptime(f"{int(day)} {month} {int(year)}", "%d %b %Y").date()


def parse_schedule(page: str) -> list[SteamEvent]:
    """
    The seasonal sales, themed fests and Next Fests on the page, leaving out cancelled ones and any that can't be read.
    """
    events: list[SteamEvent] = []

    for name, dates in SEASONAL.findall(page):
        match = SEASONAL_DATES.search(dates)
        try:
            starts, ends = (
                (parse_day(*match.group(1, 2, 3)), parse_day(*match.group(4, 5, 6))) if match else (None, None))
        except ValueError:
            continue
        events.append(SteamEvent(name=html.unescape(name).strip(), kind="sale", starts_on=starts, ends_on=ends))

    for year, table in FESTS.findall(page):
        for start_month, start_day, end_month, end_day, name in FEST_ROW.findall(table):
            try:
                starts = parse_day(start_day, start_month, year)
                ends = parse_day(end_day, end_month, year)
            except ValueError:
                continue
            if ends < starts:
                ends = ends.replace(year=ends.year + 1)
            events.append(SteamEvent(name=html.unescape(name).strip(), kind="fest", starts_on=starts, ends_on=ends))

    for dates, cancelled in NEXT_FEST.findall(page):
        match = NEXT_FEST_DATES.search(dates)
        if cancelled or not match:
            continue
        start_month, start_day, end_month, end_day, year = match.groups()
        try:
            starts = parse_day(start_day, start_month, year)
            ends = parse_day(end_day, end_month or start_month, year)
        except ValueError:
            continue
        name = f"Next Fest {starts.strftime('%B')} {starts.year}"
        events.append(SteamEvent(name=name, kind="next_fest", starts_on=starts, ends_on=ends))

    return events


class SteamSchedule:
    """
    Steam's calendar, kept in memory and read again once a day. Keeps the last calendar that could be read, so a change
    to the page or a failed request doesn't empty it.
    """

    def __init__(self, refresh_seconds: int = REFRESH_SECONDS) -> None:
        self.refresh_seconds = refresh_seconds
        self.events: list[SteamEvent] = []
        self.refreshed_at: float | None = None
        self.refreshing = threading.Lock()

    def refresh(self) -> None:
        """
        Reads the calendar again, keeping the old one when the page can't be read or has no events on it.
        """
        try:
            response = httpx.get(SCHEDULE_URL, timeout=TIMEOUT_SECONDS, follow_redirects=True)
            response.raise_for_status()
            events = parse_schedule(response.text)
        except (httpx.HTTPError, ValueError) as error:
            logger.warning("Could not read Steam's event calendar: %s", error)
            self.refreshed_at = time.monotonic()
            return

        self.refreshed_at = time.monotonic()
        if not events:
            logger.warning("Steam's event calendar had no events that could be read, keeping the last one")
            return
        self.events = events
        logger.info("Loaded %d events from Steam's calendar", len(events))

    def refresh_in_background(self) -> None:
        """
        Starts reading the calendar again when it's older than the refresh interval, without waiting for it.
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

    def running(self, today: date) -> list[SteamEvent]:
        """
        The events that have started and not ended yet.
        """
        self.refresh_in_background()
        return [
            event for event in self.events
            if event.starts_on and event.ends_on and event.starts_on <= today <= event.ends_on
        ]

    def upcoming(self, today: date) -> list[SteamEvent]:
        """
        The events that haven't started yet, soonest first, then the ones without dates.
        """
        self.refresh_in_background()
        dated = sorted(
            (event for event in self.events if event.starts_on and event.starts_on > today), key=lambda e: e.starts_on)
        return [*dated, *(event for event in self.events if event.starts_on is None)]
