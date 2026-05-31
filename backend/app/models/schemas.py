import uuid
from typing import Any

from pydantic import BaseModel


# --- Match schemas ---

class LiveMatchResponse(BaseModel):
    match_id: str
    series_id: str
    status: str
    teams: list[str]
    score: str | None = None


class MatchDetailResponse(BaseModel):
    match_id: str
    series_id: str
    status: str
    data: dict[str, Any]


class ScorecardResponse(BaseModel):
    match_id: str
    batting: list[dict[str, Any]]
    bowling: list[dict[str, Any]]
    fall_of_wickets: list[dict[str, Any]]


# --- Player schemas ---

class PlayerResponse(BaseModel):
    player_id: str
    name: str
    data: dict[str, Any]


# --- Series schemas ---

class SeriesResponse(BaseModel):
    series_id: str
    name: str
    data: dict[str, Any]


# --- User schemas ---

class UserRegisterRequest(BaseModel):
    expo_push_token: str | None = None


class UserRegisterResponse(BaseModel):
    user_id: uuid.UUID


class FavouriteRequest(BaseModel):
    entity_type: str  # 'team' | 'player' | 'series'
    entity_id: str


class FavouriteResponse(BaseModel):
    user_id: uuid.UUID
    entity_type: str
    entity_id: str


# --- Error schema (RFC 7807) ---

class ProblemDetail(BaseModel):
    type: str = "about:blank"
    title: str
    status: int
    detail: str | None = None
