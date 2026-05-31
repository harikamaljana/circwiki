from fastapi import APIRouter, HTTPException, Request

from app.limiter import limiter
from app.services import cache as cache_svc
from app.services.cricket import fetch_player

router = APIRouter(prefix="/players", tags=["players"])


@router.get("/{player_id}")
@limiter.limit("30/minute")
async def get_player(player_id: str, request: Request):
    """Return player profile and career stats. Cached for 1 hour."""
    cached = cache_svc.get_player(player_id)
    if cached is not None:
        return cached

    data = await fetch_player(player_id)
    if data is None:
        raise HTTPException(status_code=404, detail=f"Player {player_id} not found")

    cache_svc.set_player(player_id, data)
    return data
