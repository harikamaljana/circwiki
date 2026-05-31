import pytest


async def test_register_user(client):
    """POST /users/register creates a user and returns a UUID."""
    r = await client.post(
        "/api/v1/users/register",
        json={"expo_push_token": "ExponentPushToken[test-token-123]"},
    )
    assert r.status_code == 201
    body = r.json()
    assert "user_id" in body
    return body["user_id"]


async def test_register_user_no_token(client):
    """POST /users/register works without a push token."""
    r = await client.post("/api/v1/users/register", json={})
    assert r.status_code == 201
    assert "user_id" in r.json()


async def test_add_and_list_favourites(client):
    """Register a user, add a favourite, list it back."""
    reg = await client.post(
        "/api/v1/users/register",
        json={"expo_push_token": "ExponentPushToken[fav-test]"},
    )
    user_id = reg.json()["user_id"]

    add = await client.post(
        f"/api/v1/users/{user_id}/favourites",
        json={"entity_type": "team", "entity_id": "4340"},
    )
    assert add.status_code == 201

    lst = await client.get(f"/api/v1/users/{user_id}/favourites")
    assert lst.status_code == 200
    favs = lst.json()
    assert len(favs) == 1
    assert favs[0]["entity_type"] == "team"
    assert favs[0]["entity_id"] == "4340"


async def test_remove_favourite(client):
    """Add then remove a favourite; list should be empty."""
    reg = await client.post("/api/v1/users/register", json={})
    user_id = reg.json()["user_id"]

    await client.post(
        f"/api/v1/users/{user_id}/favourites",
        json={"entity_type": "player", "entity_id": "253802"},
    )

    delete = await client.delete(
        f"/api/v1/users/{user_id}/favourites/253802",
        params={"entity_type": "player"},
    )
    assert delete.status_code == 204

    lst = await client.get(f"/api/v1/users/{user_id}/favourites")
    assert lst.json() == []


async def test_add_favourite_invalid_entity_type(client):
    """Adding a favourite with an invalid entity_type returns 422."""
    reg = await client.post("/api/v1/users/register", json={})
    user_id = reg.json()["user_id"]

    r = await client.post(
        f"/api/v1/users/{user_id}/favourites",
        json={"entity_type": "invalid", "entity_id": "123"},
    )
    assert r.status_code == 422


async def test_favourites_unknown_user(client):
    """Accessing favourites for a non-existent user returns 404."""
    fake_id = "00000000-0000-0000-0000-000000000000"
    r = await client.get(f"/api/v1/users/{fake_id}/favourites")
    assert r.status_code == 404
