# Cricket App — Technical Specification

**Version:** 1.0.0  
**Date:** 2026-05-31  
**Status:** Draft

---

## Table of Contents

1. [Overview](#overview)
2. [System Architecture](#system-architecture)
3. [Technology Stack](#technology-stack)
4. [Backend Specification](#backend-specification)
5. [Frontend Specification](#frontend-specification)
6. [Home Screen Widgets](#home-screen-widgets)
7. [Data Layer](#data-layer)
8. [API Design](#api-design)
9. [Real-Time Updates](#real-time-updates)
10. [Push Notifications](#push-notifications)
11. [Hosting & Deployment](#hosting--deployment)
12. [Development Workflow](#development-workflow)
13. [Free Tier Limits & Constraints](#free-tier-limits--constraints)

---

## Overview

A cross-platform mobile app (iOS & Android) providing live cricket scores, match details, player stats, and series information, powered by [python-espncricinfo](https://github.com/outside-edge/python-espncricinfo). The app includes native home screen widgets for at-a-glance score viewing.

The entire stack uses free-tier services — no paid infrastructure is required to build, run, and distribute the app to other users.

### Core Features

- Live match scores and commentary
- Match scorecards (batting, bowling, fall of wickets)
- Player profiles and career statistics
- Series/tournament listings
- Favourite teams and players
- Home screen widgets (iOS & Android) showing live scores
- Push notifications for wickets, match start, and result

---

## System Architecture

```
┌─────────────────────────────────────────────────┐
│                 Mobile App (Expo)                │
│         iOS / Android + Home Widgets             │
└────────────┬────────────────────┬────────────────┘
             │ REST               │ WebSocket
             ▼                    ▼
┌─────────────────────────────────────────────────┐
│              FastAPI Backend (Railway)           │
│   ┌──────────────┐    ┌──────────────────────┐  │
│   │  REST routes  │    │  WebSocket manager   │  │
│   └──────────────┘    └──────────────────────┘  │
│   ┌─────────────────────────────────────────┐   │
│   │       APScheduler (background jobs)      │   │
│   └─────────────────────────────────────────┘   │
└────────┬──────────────────────────┬─────────────┘
         │                          │
         ▼                          ▼
┌──────────────────┐    ┌───────────────────────┐
│  Redis (Upstash) │    │  PostgreSQL (Neon DB)  │
│  Score cache     │    │  Users, favourites,    │
│  Rate limiting   │    │  match history         │
└──────────────────┘    └───────────────────────┘
         │
         ▼
┌──────────────────┐
│  ESPNCricinfo    │
│  (via Playwright │
│   WebKit scrape) │
└──────────────────┘
```

---

## Technology Stack

| Layer | Technology | Rationale | Cost |
|---|---|---|---|
| Mobile app | React Native + Expo SDK 51+ | Single codebase for iOS & Android | Free |
| Home widgets | react-native-widget-extension | WidgetKit (iOS) + App Widgets (Android) | Free |
| Push notifications | Expo Notifications | Built-in, no extra service needed | Free |
| Backend framework | FastAPI (Python 3.11+) | Async, fast, matches Python library | Free |
| Background jobs | APScheduler 3.x | In-process scheduler, no Redis queue needed | Free |
| Cricket data | python-espncricinfo 1.0.0 | Playwright/WebKit-based scraping | Free |
| Cache | Upstash Redis | 10,000 req/day free tier | Free |
| Database | Neon DB (PostgreSQL 16) | 0.5 GB storage free tier | Free |
| ORM | SQLAlchemy 2.x + Alembic | Migrations and async queries | Free |
| Backend hosting | Railway | 500 hours/month free hobby tier | Free |
| App builds | Expo EAS | 30 builds/month free tier | Free |
| App distribution | Apple App Store + Google Play | One-time fees only | $99/yr + $25 one-time |

---

## Backend Specification

### Runtime Requirements

- Python 3.11+
- Playwright with WebKit browser (required by python-espncricinfo)
- 512 MB RAM minimum (Playwright is memory-hungry)

### Project Structure

```
backend/
├── app/
│   ├── main.py               # FastAPI app entry point
│   ├── config.py             # Settings via pydantic-settings
│   ├── database.py           # Async SQLAlchemy engine
│   ├── redis_client.py       # Upstash Redis connection
│   ├── scheduler.py          # APScheduler setup
│   ├── routers/
│   │   ├── matches.py        # /matches endpoints
│   │   ├── players.py        # /players endpoints
│   │   ├── series.py         # /series endpoints
│   │   └── users.py          # /users endpoints
│   ├── services/
│   │   ├── cricket.py        # python-espncricinfo wrappers
│   │   ├── notifications.py  # Expo push notification sender
│   │   └── cache.py          # Redis read/write helpers
│   ├── models/
│   │   ├── db.py             # SQLAlchemy ORM models
│   │   └── schemas.py        # Pydantic request/response schemas
│   └── websocket/
│       └── manager.py        # WebSocket connection manager
├── alembic/                  # DB migrations
├── Dockerfile
├── railway.toml
└── requirements.txt
```

### Key Dependencies

```
fastapi>=0.111.0
uvicorn[standard]>=0.29.0
python-espncricinfo>=1.0.0
playwright>=1.44.0
apscheduler>=3.10.4
sqlalchemy[asyncio]>=2.0.0
asyncpg>=0.29.0
alembic>=1.13.0
redis>=5.0.4
pydantic-settings>=2.2.0
httpx>=0.27.0
```

### Playwright Setup on Railway

The `Dockerfile` must install the WebKit browser after installing Python dependencies:

```dockerfile
FROM python:3.11-slim

RUN apt-get update && apt-get install -y \
    libwoff1 libopus0 libwebp7 libwebpdemux2 libenchant-2-2 \
    libgudev-1.0-0 libsecret-1-0 libhyphen0 libgdk-pixbuf2.0-0 \
    libegl1 libnotify4 libxslt1.1 libgles2 gstreamer1.0-libav \
    --no-install-recommends && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
RUN playwright install webkit

COPY . .
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

### Background Polling

APScheduler runs inside the FastAPI process and polls ESPNCricinfo every 30 seconds for live matches. Scores are written to Redis with a 25-second TTL.

```python
# scheduler.py
from apscheduler.schedulers.asyncio import AsyncIOScheduler

scheduler = AsyncIOScheduler()

@scheduler.scheduled_job("interval", seconds=30)
async def poll_live_scores():
    summary = Summary()
    for ref in summary.matches:
        match = ref.to_match()
        await cache.set(f"match:{match.match_id}", match.as_dict(), ttl=25)
        await notify_subscribers(match)
```

---

## Frontend Specification

### Project Structure

```
mobile/
├── app/
│   ├── (tabs)/
│   │   ├── index.tsx         # Live matches tab
│   │   ├── scores.tsx        # Recent results
│   │   ├── series.tsx        # Tournaments/series
│   │   └── profile.tsx       # User preferences
│   ├── match/[id].tsx        # Match detail screen
│   ├── player/[id].tsx       # Player profile screen
│   └── _layout.tsx           # Root layout
├── components/
│   ├── ScoreCard.tsx
│   ├── BatsmanRow.tsx
│   ├── BowlerRow.tsx
│   ├── MatchSummaryCard.tsx
│   └── LiveBadge.tsx
├── hooks/
│   ├── useWebSocket.ts       # WS connection to backend
│   ├── useMatches.ts
│   └── usePlayer.ts
├── services/
│   └── api.ts                # REST API client (axios)
├── widgets/                  # Home screen widget code
│   ├── ios/
│   └── android/
├── app.json
└── eas.json
```

### Key Dependencies

```json
{
  "expo": "~51.0.0",
  "react-native": "0.74.x",
  "expo-router": "~3.5.0",
  "expo-notifications": "~0.28.0",
  "react-native-widget-extension": "^0.8.0",
  "@tanstack/react-query": "^5.0.0",
  "axios": "^1.7.0",
  "zustand": "^4.5.0",
  "nativewind": "^4.0.0"
}
```

### State Management

- **TanStack Query** for server state (match data, player stats) with 30-second refetch intervals on live matches
- **Zustand** for local UI state (favourites, notification preferences)
- **AsyncStorage** for persisting user preferences

---

## Home Screen Widgets

### iOS (WidgetKit via react-native-widget-extension)

Widgets are written in Swift and communicate with the React Native app via App Groups shared storage. The backend writes a compact JSON score snapshot to Redis; the app fetches it on a background refresh timeline and writes it to the shared container.

Three widget sizes are supported:

| Size | Content |
|---|---|
| Small | Team names + current score |
| Medium | Score + last 5 overs + current batsmen |
| Large | Full live scorecard |

### Android (App Widgets)

Android widgets use `react-native-widget-extension`'s Android provider. They read from SharedPreferences (populated by the RN app) and update on a 30-minute Android system interval, supplemented by FCM data messages for immediate live updates.

### Widget Data Flow

```
Backend (Redis) → App background fetch → Shared storage → Widget timeline refresh → Screen
```

---

## Data Layer

### PostgreSQL Schema (Neon DB)

```sql
-- Users and preferences
CREATE TABLE users (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    expo_push_token TEXT,
    created_at  TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE user_favourites (
    user_id     UUID REFERENCES users(id) ON DELETE CASCADE,
    entity_type TEXT NOT NULL,   -- 'team' | 'player' | 'series'
    entity_id   TEXT NOT NULL,
    PRIMARY KEY (user_id, entity_type, entity_id)
);

-- Match cache (longer-lived than Redis)
CREATE TABLE match_snapshots (
    match_id    TEXT PRIMARY KEY,
    series_id   TEXT NOT NULL,
    data        JSONB NOT NULL,
    fetched_at  TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_match_snapshots_fetched ON match_snapshots(fetched_at DESC);
```

### Redis Key Schema (Upstash)

| Key | Value | TTL |
|---|---|---|
| `live:matches` | JSON array of live MatchRef objects | 25s |
| `match:{match_id}` | Full match JSON snapshot | 25s |
| `player:{player_id}` | Player profile JSON | 1 hour |
| `series:{series_id}` | Series JSON | 10 minutes |
| `ratelimit:{ip}` | Request counter | 60s |

---

## API Design

### Base URL

`https://<your-app>.railway.app/api/v1`

### Endpoints

#### Matches

| Method | Path | Description |
|---|---|---|
| GET | `/matches/live` | All currently live matches |
| GET | `/matches/recent` | Recent matches (last 7 days) |
| GET | `/matches/{match_id}` | Full match detail (requires series_id query param) |
| GET | `/matches/{match_id}/scorecard` | Batting + bowling scorecard |

#### Players

| Method | Path | Description |
|---|---|---|
| GET | `/players/{player_id}` | Player profile and career stats |

#### Series

| Method | Path | Description |
|---|---|---|
| GET | `/series/{series_id}` | Series details and fixtures |

#### Users

| Method | Path | Description |
|---|---|---|
| POST | `/users/register` | Register device push token |
| POST | `/users/{user_id}/favourites` | Add favourite team/player |
| DELETE | `/users/{user_id}/favourites/{entity_id}` | Remove favourite |
| GET | `/users/{user_id}/favourites` | List favourites |

### Response Format

All endpoints return JSON. Errors follow RFC 7807:

```json
{
  "type": "https://example.com/errors/not-found",
  "title": "Match not found",
  "status": 404,
  "detail": "No match found with id 1234567"
}
```

---

## Real-Time Updates

### WebSocket Protocol

Clients connect to `wss://<host>/ws/scores` after obtaining a JWT from the REST API.

**Subscribe to a match:**
```json
{ "action": "subscribe", "match_id": "1478914" }
```

**Unsubscribe:**
```json
{ "action": "unsubscribe", "match_id": "1478914" }
```

**Server push (score update):**
```json
{
  "type": "score_update",
  "match_id": "1478914",
  "data": {
    "batting_team": "IND Women",
    "score": "142/3",
    "overs": "17.2",
    "crr": "8.19"
  },
  "timestamp": "2026-05-31T14:32:10Z"
}
```

The WebSocket manager broadcasts to all subscribers of a match_id whenever the APScheduler job detects a score change.

---

## Push Notifications

Expo Push Notifications are used for the following events:

| Event | Trigger condition |
|---|---|
| Match started | Match transitions to live status |
| Wicket | A wicket falls in a match the user follows |
| Half-century / Century | Batsman reaches milestone |
| Match result | Match ends |

Notifications are sent server-side via the Expo Push API (`https://exp.host/--/api/v2/push/send`) using stored `expo_push_token` values.

Tokens are registered when the app first launches and the user grants notification permission.

---

## Hosting & Deployment

### Railway (Backend)

`railway.toml`:

```toml
[build]
builder = "DOCKERFILE"

[deploy]
startCommand = "uvicorn app.main:app --host 0.0.0.0 --port $PORT"
healthcheckPath = "/health"
healthcheckTimeout = 30
restartPolicyType = "ON_FAILURE"
restartPolicyMaxRetries = 3

[[services]]
name = "cricket-api"
```

Environment variables required in Railway dashboard:

```
DATABASE_URL=postgresql+asyncpg://...   # from Neon DB
REDIS_URL=rediss://...                  # from Upstash
SECRET_KEY=<random 32-byte hex>
EXPO_ACCESS_TOKEN=<from expo.dev>
```

### Expo EAS (Mobile App)

`eas.json`:

```json
{
  "cli": { "version": ">= 10.0.0" },
  "build": {
    "development": {
      "developmentClient": true,
      "distribution": "internal"
    },
    "preview": {
      "distribution": "internal",
      "android": { "buildType": "apk" }
    },
    "production": {}
  },
  "submit": {
    "production": {}
  }
}
```

Build commands:

```bash
eas build --platform all --profile production   # build for both stores
eas submit --platform all                        # submit to App Store + Play Store
eas update --branch production --message "..."  # OTA update (no store review)
```

---

## Development Workflow

### Local Setup

```bash
# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install webkit
cp .env.example .env    # fill in local DB and Redis URLs
uvicorn app.main:app --reload

# Frontend
cd mobile
npm install
npx expo start
```

### Recommended Local Services

Use Docker Compose for local Redis and Postgres to avoid consuming free-tier quotas during development:

```yaml
# docker-compose.yml
services:
  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: cricket
      POSTGRES_PASSWORD: dev
    ports: ["5432:5432"]

  redis:
    image: redis:7-alpine
    ports: ["6379:6379"]
```

### Git Branch Strategy

| Branch | Purpose |
|---|---|
| `main` | Production — auto-deploys to Railway |
| `develop` | Integration branch for features |
| `feature/*` | Individual feature branches |

---

## Free Tier Limits & Constraints

| Service | Free Limit | Mitigation |
|---|---|---|
| Railway | 500 hours/month; sleeps after inactivity | Use health check ping to keep awake; upgrade ($5/mo) if needed |
| Upstash Redis | 10,000 commands/day | Aggressive caching; serve widget data from Redis, not Postgres |
| Neon DB | 0.5 GB storage, 1 compute unit | Archive old match snapshots; use JSONB efficiently |
| Expo EAS | 30 builds/month (free) | Reserve production builds; use `expo start` + Expo Go for development |
| ESPNCricinfo | No official rate limit; ethical scraping expected | Poll no more than once every 30 seconds; cache aggressively |

> **Important:** python-espncricinfo uses Playwright/WebKit to bypass Akamai CDN protections on ESPNCricinfo. This adds ~200 MB to the Docker image and increases cold-start time. Keep the Playwright browser instance alive between requests rather than re-launching it per request.
