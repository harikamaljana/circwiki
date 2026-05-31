import uuid

from fastapi import APIRouter, HTTPException, Request
from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.limiter import limiter
from app.models.schemas import FavouriteRequest, UserRegisterRequest

router = APIRouter(prefix="/users", tags=["users"])

_VALID_ENTITY_TYPES = {"team", "player", "series"}


@router.post("/register", status_code=201)
@limiter.limit("10/minute")
async def register_user(body: UserRegisterRequest, request: Request):
    """Register a device and store its Expo push token. Returns the user UUID."""
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                INSERT INTO users (id, expo_push_token, created_at)
                VALUES (gen_random_uuid(), :token, NOW())
                RETURNING id
                """
            ),
            {"token": body.expo_push_token},
        )
        user_id = result.scalar_one()
        await session.commit()
    return {"user_id": str(user_id)}


@router.get("/{user_id}/favourites")
@limiter.limit("60/minute")
async def list_favourites(user_id: uuid.UUID, request: Request):
    """Return all favourites for a user."""
    await _assert_user_exists(user_id)
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text(
                """
                SELECT entity_type, entity_id
                FROM user_favourites
                WHERE user_id = :user_id
                """
            ),
            {"user_id": str(user_id)},
        )
        rows = result.fetchall()
    return [{"entity_type": r[0], "entity_id": r[1]} for r in rows]


@router.post("/{user_id}/favourites", status_code=201)
@limiter.limit("30/minute")
async def add_favourite(user_id: uuid.UUID, body: FavouriteRequest, request: Request):
    """Add a team, player, or series to a user's favourites."""
    if body.entity_type not in _VALID_ENTITY_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"entity_type must be one of {sorted(_VALID_ENTITY_TYPES)}",
        )
    await _assert_user_exists(user_id)
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                """
                INSERT INTO user_favourites (user_id, entity_type, entity_id)
                VALUES (:user_id, :entity_type, :entity_id)
                ON CONFLICT DO NOTHING
                """
            ),
            {
                "user_id": str(user_id),
                "entity_type": body.entity_type,
                "entity_id": body.entity_id,
            },
        )
        await session.commit()
    return {"user_id": str(user_id), "entity_type": body.entity_type, "entity_id": body.entity_id}


@router.delete("/{user_id}/favourites/{entity_id}", status_code=204)
@limiter.limit("30/minute")
async def remove_favourite(
    user_id: uuid.UUID, entity_id: str, entity_type: str, request: Request
):
    """Remove a favourite. entity_type query param required (team|player|series)."""
    if entity_type not in _VALID_ENTITY_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"entity_type must be one of {sorted(_VALID_ENTITY_TYPES)}",
        )
    await _assert_user_exists(user_id)
    async with AsyncSessionLocal() as session:
        await session.execute(
            text(
                """
                DELETE FROM user_favourites
                WHERE user_id = :user_id
                  AND entity_type = :entity_type
                  AND entity_id = :entity_id
                """
            ),
            {
                "user_id": str(user_id),
                "entity_type": entity_type,
                "entity_id": entity_id,
            },
        )
        await session.commit()


async def _assert_user_exists(user_id: uuid.UUID) -> None:
    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT 1 FROM users WHERE id = :user_id"),
            {"user_id": str(user_id)},
        )
        if result.fetchone() is None:
            raise HTTPException(status_code=404, detail=f"User {user_id} not found")
