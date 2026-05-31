import threading

from app.cache import (
    _lock,
    live_matches_cache,
    match_cache,
    player_cache,
    series_cache,
)


def get_live_matches() -> list | None:
    with _lock:
        return live_matches_cache.get("live")


def set_live_matches(data: list) -> None:
    with _lock:
        live_matches_cache["live"] = data


def get_match(match_id: str) -> dict | None:
    with _lock:
        return match_cache.get(match_id)


def set_match(match_id: str, data: dict) -> None:
    with _lock:
        match_cache[match_id] = data


def get_player(player_id: str) -> dict | None:
    with _lock:
        return player_cache.get(player_id)


def set_player(player_id: str, data: dict) -> None:
    with _lock:
        player_cache[player_id] = data


def get_series(series_id: str) -> dict | None:
    with _lock:
        return series_cache.get(series_id)


def set_series(series_id: str, data: dict) -> None:
    with _lock:
        series_cache[series_id] = data
