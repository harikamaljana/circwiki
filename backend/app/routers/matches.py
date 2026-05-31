from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.limiter import limiter
from app.services import cache as cache_svc
from app.services.cricket import fetch_match_detail

router = APIRouter(prefix="/matches", tags=["matches"])


async def _get_match_from_db(match_id: str) -> dict | None:
    """Read the latest snapshot for a match from Postgres."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT data FROM match_snapshots WHERE match_id = :match_id"),
            {"match_id": match_id},
        )
        row = result.fetchone()
        return row[0] if row else None


@router.get("/live")
@limiter.limit("60/minute")
async def get_live_matches(request: Request):
    """Return all currently live matches. Served from in-process cache; falls back to DB."""
    cached = cache_svc.get_live_matches()
    if cached is not None:
        return cached

    # Cache miss — pull recent snapshots from DB as fallback
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT data FROM match_snapshots
                WHERE fetched_at >= :since
                ORDER BY fetched_at DESC
                LIMIT 50
                """
            ),
            {"since": datetime.now(timezone.utc) - timedelta(minutes=2)},
        )
        rows = result.fetchall()

    return [row[0] for row in rows]


@router.get("/recent")
@limiter.limit("60/minute")
async def get_recent_matches(request: Request):
    """Return matches from the past 7 days, newest first."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT data FROM match_snapshots
                WHERE fetched_at >= :since
                ORDER BY fetched_at DESC
                LIMIT 50
                """
            ),
            {"since": datetime.now(timezone.utc) - timedelta(days=7)},
        )
        rows = result.fetchall()
    return [row[0] for row in rows]


@router.get("/{match_id}")
@limiter.limit("30/minute")
async def get_match(match_id: str, request: Request):
    """Return full match detail. Cache-first; fetches from ESPNCricinfo on miss."""
    cached = cache_svc.get_match(match_id)
    if cached is not None:
        return cached

    # Try DB for match metadata needed to construct the scrape URL
    db_data = await _get_match_from_db(match_id)
    if db_data is None:
        raise HTTPException(status_code=404, detail=f"Match {match_id} not found")

    # Fetch fresh detail using stored metadata
    detail = await fetch_match_detail(match_id, match_meta=db_data)
    if detail is None:
        # Return DB snapshot even if live fetch failed
        return db_data

    cache_svc.set_match(match_id, detail)
    return detail


@router.get("/{match_id}/scorecard")
@limiter.limit("30/minute")
async def get_scorecard(match_id: str, request: Request):
    """Return the scorecard sub-object for a match."""
    cached = cache_svc.get_match(match_id)
    match_data = cached

    if match_data is None:
        db_data = await _get_match_from_db(match_id)
        if db_data is None:
            raise HTTPException(status_code=404, detail=f"Match {match_id} not found")
        match_data = db_data

    scorecard = match_data.get("scorecard")
    if scorecard is None:
        raise HTTPException(
            status_code=404,
            detail=f"Scorecard not yet available for match {match_id}",
        )
    return {
        "match_id": match_id,
        "teams": match_data.get("teams", []),
        "scorecard": scorecard,
    }
