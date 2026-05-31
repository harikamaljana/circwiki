from fastapi import APIRouter

router = APIRouter(prefix="/users", tags=["users"])


# TODO Phase 3: implement endpoints
# POST /users/register
# POST /users/{user_id}/favourites
# DELETE /users/{user_id}/favourites/{entity_id}
# GET /users/{user_id}/favourites
