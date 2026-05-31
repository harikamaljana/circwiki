from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.limiter import limiter
from app.services import cache as cache_svc
from app.services.cricket import fetch_series

router = APIRouter(prefix="/series", tags=["series"])


async def _get_series_meta_from_db(series_id: str) -> dict | None:
    """Pull series slug + object_id from a recent match snapshot for this series."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT data FROM match_snapshots
                WHERE series_id = :series_id
                ORDER BY fetched_at DESC
                LIMIT 1
                """
            ),
            {"series_id": series_id},
        )
        row = result.fetchone()
        if row is None:
            return None
        match_data = row[0]
        return {
            "series_slug": match_data.get("series_slug", ""),
            "series_object_id": match_data.get("series_object_id", ""),
        }


@router.get("/{series_id}")
@limiter.limit("30/minute")
async def get_series(series_id: str, request: Request):
    """Return series details. Cached for 10 minutes."""
    cached = cache_svc.get_series(series_id)
    if cached is not None:
        return cached

    # Need slug + object_id to build the URL — look up from a known match snapshot
    series_meta = await _get_series_meta_from_db(series_id)
    if series_meta is None:
        raise HTTPException(status_code=404, detail=f"Series {series_id} not found")

    data = await fetch_series(series_id, series_meta=series_meta)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Series {series_id} not found")

    cache_svc.set_series(series_id, data)
    return data
