"""
APScheduler setup and background polling job.

poll_live_scores() runs every 30 seconds:
  1. Fetch all live match summaries from ESPNCricinfo scores page
  2. For each match with changed score, fetch full detail (scorecard page)
  3. Write to cachetools + upsert to Postgres match_snapshots
  4. Detect score changes and broadcast via WebSocket (Phase 4)
  5. Trigger push notifications for events (Phase 7)
"""

import hashlib
import json
import logging
from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.services import cache as cache_svc
from app.services.cricket import fetch_live_matches, fetch_match_detail

logger = logging.getLogger(__name__)

scheduler = AsyncIOScheduler()

# Track previous score fingerprint per match_id for change detection
_prev_scores: dict[str, str] = {}


def _score_fingerprint(match_data: dict) -> str:
    """Return a short hash of the score-relevant fields."""
    score_fields = {
        "status": match_data.get("status"),
        "status_text": match_data.get("status_text"),
        "state": match_data.get("state"),
        "teams": [
            {"score": t.get("score"), "score_info": t.get("score_info")}
            for t in match_data.get("teams", [])
        ],
    }
    return hashlib.md5(
        json.dumps(score_fields, sort_keys=True).encode()
    ).hexdigest()


async def _upsert_match_snapshot(match_data: dict) -> None:
    match_id = match_data["match_id"]
    series_id = match_data.get("series_id") or ""
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                """
                INSERT INTO match_snapshots (match_id, series_id, data, fetched_at)
                VALUES (:match_id, :series_id, :data, :fetched_at)
                ON CONFLICT (match_id) DO UPDATE
                SET series_id  = EXCLUDED.series_id,
                    data       = EXCLUDED.data,
                    fetched_at = EXCLUDED.fetched_at
                """
            ),
            {
                "match_id": match_id,
                "series_id": series_id,
                "data": json.dumps(match_data),  # pass JSON string; Postgres casts to JSONB
                "fetched_at": datetime.now(timezone.utc),
            },
        )
        await session.commit()


async def _notify_subscribers(match_data: dict, changed: bool) -> None:
    """Broadcast score update over WebSocket. Wired up in Phase 4."""
    if not changed:
        return
    # Phase 4: import manager and call manager.broadcast(match_id, payload)
    pass


async def _send_event_notifications(
    match_data: dict, prev_data: dict | None
) -> None:
    """Trigger push notifications for wickets, milestones, etc. Wired in Phase 7."""
    pass


@scheduler.scheduled_job("interval", seconds=30, id="poll_live_scores")
async def poll_live_scores() -> None:
    logger.info("Polling live scores...")
    try:
        live_matches = await fetch_live_matches()
    except Exception as exc:
        logger.error("Could not fetch live matches: %s", exc)
        return

    live_summary = []

    for match_meta in live_matches:
        match_id = match_meta["match_id"]
        cached = cache_svc.get_match(match_id)

        # Use cached data as starting point; merge with fresh summary
        match_data = {**(cached or {}), **match_meta}

        # Score change detection
        fingerprint = _score_fingerprint(match_data)
        prev_fingerprint = _prev_scores.get(match_id)
        changed = fingerprint != prev_fingerprint
        _prev_scores[match_id] = fingerprint

        if changed or cached is None:
            # Fetch full scorecard only when score has changed
            detail = await fetch_match_detail(match_id, match_meta=match_meta)
            if detail:
                match_data = detail
            cache_svc.set_match(match_id, match_data)
            try:
                await _upsert_match_snapshot(match_data)
            except Exception as exc:
                logger.error("DB upsert failed for match %s: %s", match_id, exc)

        await _notify_subscribers(match_data, changed)

        live_summary.append(
            {
                "match_id": match_data["match_id"],
                "series_id": match_data.get("series_id"),
                "state": match_data.get("state"),
                "status": match_data.get("status"),
                "status_text": match_data.get("status_text"),
                "teams": match_data.get("teams", []),
            }
        )

    cache_svc.set_live_matches(live_summary)
    logger.info("Poll complete — %d live matches", len(live_summary))
