"""
Cricket data service — custom Playwright-based ESPNCricinfo scraper.

python-espncricinfo 0.5.8 uses requests which are blocked by Akamai (403).
We use Playwright/WebKit to bypass the CDN and parse the Next.js __NEXT_DATA__
JSON embedded in every ESPNCricinfo page.

All fetch functions return plain dicts (JSON-safe) or None on failure.
"""

import json
import logging

from bs4 import BeautifulSoup

from app.services import playwright_client

logger = logging.getLogger(__name__)

_SCORES_URL = "https://www.espncricinfo.com/scores"
_SERIES_URL = "https://www.espncricinfo.com/cricket-series/{series_slug}-{series_object_id}"
_MATCH_URL = (
    "https://www.espncricinfo.com/series/{series_slug}-{series_object_id}"
    "/{match_slug}-{match_object_id}/live-cricket-scorecard"
)


def _parse_next_data(html: str) -> dict | None:
    """Extract and parse the __NEXT_DATA__ JSON block from a Next.js page."""
    soup = BeautifulSoup(html, "html.parser")
    tag = soup.find("script", id="__NEXT_DATA__")
    if not tag or not tag.string:
        return None
    try:
        return json.loads(tag.string)
    except json.JSONDecodeError as exc:
        logger.error("__NEXT_DATA__ JSON parse error: %s", exc)
        return None


def _serialize_match(raw: dict) -> dict:
    """Normalise a raw trendingMatch object into our internal schema."""
    series = raw.get("series") or {}
    teams = []
    for t in raw.get("teams") or []:
        team = t.get("team") or {}
        teams.append(
            {
                "id": str(team.get("id", "")),
                "name": team.get("longName", ""),
                "abbreviation": team.get("abbreviation", ""),
                "score": t.get("score", ""),
                "score_info": t.get("scoreInfo", ""),
                "is_live": t.get("isLive", False),
            }
        )
    return {
        "match_id": str(raw["id"]),
        "object_id": str(raw.get("objectId", "")),
        "series_id": str(series.get("id", "")),
        "series_object_id": str(series.get("objectId", "")),
        "series_slug": series.get("slug", ""),
        "series_name": series.get("longName", series.get("name", "")),
        "match_slug": raw.get("slug", ""),
        "state": raw.get("state", ""),       # LIVE | POST | PRE
        "status": raw.get("status", ""),
        "status_text": raw.get("statusText", ""),
        "title": raw.get("title", ""),
        "format": raw.get("format", ""),
        "teams": teams,
        "ground": (raw.get("ground") or {}).get("name", ""),
        "start_time": raw.get("startTime", ""),
        "live_overs": raw.get("liveOvers"),
        "live_inning": raw.get("liveInning"),
        "scorecard": None,  # populated by fetch_match_detail
    }


async def fetch_live_matches() -> list[dict]:
    """
    Fetch live match summaries from the ESPNCricinfo scores page.
    Returns a list of serialised match dicts; state='LIVE' entries are live.
    """
    try:
        html = await playwright_client.fetch_page_content(_SCORES_URL)
    except Exception as exc:
        logger.error("fetch_live_matches: page fetch failed: %s", exc)
        return []

    data = _parse_next_data(html)
    if not data:
        logger.error("fetch_live_matches: could not parse __NEXT_DATA__")
        return []

    try:
        raw_matches = (
            data["props"]["editionDetails"]["trendingMatches"]["matches"]
        )
    except (KeyError, TypeError) as exc:
        logger.error("fetch_live_matches: unexpected data structure: %s", exc)
        return []

    live = [m for m in raw_matches if m.get("state") in ("LIVE", "POST")]
    return [_serialize_match(m) for m in live]


async def fetch_match_detail(match_id: str, match_meta: dict | None = None) -> dict | None:
    """
    Fetch full match detail including scorecard.

    match_meta should be the serialised match dict from fetch_live_matches()
    so we can construct the URL. If not supplied, returns None — the caller
    (scheduler) always has the meta from the live matches list.
    """
    if match_meta is None:
        logger.warning("fetch_match_detail(%s): no meta supplied", match_id)
        return None

    url = _MATCH_URL.format(
        series_slug=match_meta["series_slug"],
        series_object_id=match_meta["series_object_id"],
        match_slug=match_meta["match_slug"],
        match_object_id=match_meta["object_id"],
    )

    try:
        html = await playwright_client.fetch_page_content(url, wait_ms=2000)
    except Exception as exc:
        logger.error("fetch_match_detail(%s): page fetch failed: %s", match_id, exc)
        return None

    data = _parse_next_data(html)
    if not data:
        return match_meta  # return summary data we already have

    # Try to extract scorecard innings from appPageProps
    try:
        scorecard = data["props"]["appPageProps"]["data"].get("scorecard")
    except (KeyError, TypeError):
        scorecard = None

    result = dict(match_meta)
    result["scorecard"] = scorecard
    return result


async def fetch_player(player_id: str) -> dict | None:
    """Fetch a player profile page. Returns None if unavailable."""
    url = f"https://www.espncricinfo.com/cricket-player/unknown-{player_id}"
    try:
        html = await playwright_client.fetch_page_content(url)
    except Exception as exc:
        logger.error("fetch_player(%s): %s", player_id, exc)
        return None

    data = _parse_next_data(html)
    if not data:
        return None

    try:
        player = data["props"]["appPageProps"]["data"]["player"]
        return {
            "player_id": str(player_id),
            "name": player.get("longName", ""),
            "data": player,
        }
    except (KeyError, TypeError):
        logger.error("fetch_player(%s): unexpected page structure", player_id)
        return None


async def fetch_series(series_id: str, series_meta: dict | None = None) -> dict | None:
    """Fetch series info. series_meta (slug + object_id) is needed to build the URL."""
    if series_meta is None:
        logger.warning("fetch_series(%s): no meta supplied", series_id)
        return None

    url = _SERIES_URL.format(
        series_slug=series_meta.get("series_slug", ""),
        series_object_id=series_meta.get("series_object_id", ""),
    )
    try:
        html = await playwright_client.fetch_page_content(url)
    except Exception as exc:
        logger.error("fetch_series(%s): %s", series_id, exc)
        return None

    data = _parse_next_data(html)
    if not data:
        return None

    try:
        series_data = data["props"]["appPageProps"]["data"].get("series", {})
        return {
            "series_id": str(series_id),
            "name": series_data.get("longName", series_data.get("name", "")),
            "data": series_data,
        }
    except (KeyError, TypeError):
        return None
