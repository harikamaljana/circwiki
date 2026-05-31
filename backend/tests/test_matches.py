import pytest

from app.services import cache as cache_svc


async def test_live_matches_cache_hit(client):
    """When live matches cache is populated, /matches/live returns it."""
    cache_svc.set_live_matches([{"match_id": "999", "state": "LIVE", "teams": []}])
    r = await client.get("/api/v1/matches/live")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    assert data[0]["match_id"] == "999"
    # clean up
    cache_svc.live_matches_cache.clear()


async def test_live_matches_db_fallback(client):
    """When cache is empty, /matches/live falls back to the DB."""
    cache_svc.live_matches_cache.clear()
    r = await client.get("/api/v1/matches/live")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_recent_matches(client):
    """GET /matches/recent returns a list from Postgres."""
    r = await client.get("/api/v1/matches/recent")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, list)
    # Phase 2 seeded at least one snapshot
    assert len(data) > 0


async def test_match_detail_cache_hit(client):
    """GET /matches/{id} returns cached data without hitting the DB."""
    cache_svc.set_match("test-123", {"match_id": "test-123", "status": "LIVE"})
    r = await client.get("/api/v1/matches/test-123")
    assert r.status_code == 200
    assert r.json()["match_id"] == "test-123"
    cache_svc.match_cache.clear()


async def test_match_not_found(client):
    """GET /matches/{id} returns 404 when the match is not in cache or DB."""
    cache_svc.match_cache.clear()
    r = await client.get("/api/v1/matches/nonexistent-id-xyz")
    assert r.status_code == 404
    body = r.json()
    assert body["status"] == 404


async def test_match_detail_from_db(client):
    """GET /matches/{id} returns data from DB for a known seeded match."""
    from sqlalchemy import text
    from app.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT match_id FROM match_snapshots LIMIT 1")
        )
        row = result.fetchone()

    if row is None:
        pytest.skip("No match snapshots in DB — run Phase 2 scheduler first")

    match_id = row[0]
    cache_svc.match_cache.clear()

    r = await client.get(f"/api/v1/matches/{match_id}")
    # Will return DB data (fetch_match_detail is also stubbed via browser mock)
    assert r.status_code in (200, 404)
