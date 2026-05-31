# Cricket App — Implementation Plan

**Based on:** Cricket App Tech Spec v1.0.0
**Date:** 2026-05-31
**Cache strategy:** In-process `cachetools` (replaces Upstash Redis)

---

## Phase Overview

| Phase | Name | Depends On |
|---|---|---|
| 0 | Project Scaffolding & Infrastructure | — |
| 1 | Backend Foundation | Phase 0 |
| 2 | Cricket Data Pipeline | Phase 1 |
| 3 | REST API Layer | Phase 2 |
| 4 | WebSocket & Real-Time Engine | Phase 3 |
| 5 | Mobile App Foundation | Phase 0 (parallel with 1–4) |
| 6 | Mobile Core Screens | Phase 5 + Phase 3 |
| 7 | Push Notifications | Phase 4 + Phase 6 |
| 8 | Home Screen Widgets | Phase 6 |
| 9 | Deployment & Hardening | Phase 4 + Phase 6 |
| 10 | Production Release | Phase 7 + 8 + 9 |

**Critical path:** Phase 0 → 1 → 2 → 3 → 4 → 9 → 10
Mobile (Phases 5–8) runs in parallel and converges at Phase 9.

---

## Phase 0 — Scaffolding & Infrastructure

### Tasks

**0.1 Repository Setup**
- Initialize Git with branches: `main`, `develop`, `feature/*`
- Create top-level layout:
  ```
  cricwiki/
  ├── backend/
  ├── mobile/
  ├── docker-compose.yml
  ├── .env.example
  └── README.md
  ```
- Add `.gitignore` covering `.venv`, `node_modules`, `.env`, Expo artifacts, Playwright binaries

**0.2 External Service Provisioning**
- **Neon DB** — create project, note `postgresql+asyncpg://` connection string
- **Railway** — create project, link to `main` branch for auto-deploy
- **Expo** — create account, run `eas init` to get `EAS_PROJECT_ID`
- ~~Upstash Redis~~ — **not needed** (replaced by in-process cachetools)
- Generate a `SECRET_KEY` (32-byte hex)

**0.3 Local Dev Services**
- `docker-compose.yml` with `postgres:16-alpine` only (no Redis service needed):
  ```yaml
  services:
    postgres:
      image: postgres:16-alpine
      environment:
        POSTGRES_DB: cricket
        POSTGRES_PASSWORD: dev
      ports: ["5432:5432"]
  ```

**0.4 Environment Variable Contracts**
- `backend/.env.example`:
  ```
  DATABASE_URL=postgresql+asyncpg://localhost:5432/cricket
  SECRET_KEY=
  EXPO_ACCESS_TOKEN=
  ```
- `mobile/.env.example`:
  ```
  EXPO_PUBLIC_API_URL=http://localhost:8000/api/v1
  EXPO_PUBLIC_WS_URL=ws://localhost:8000/ws/scores
  ```

### Risks
- **Railway free tier sleeps after inactivity.** A GitHub Actions ping cron to `/health` every 5 minutes mitigates this.
- **Neon DB connection pooling.** Use `?pgbouncer=true` in the connection string or limit SQLAlchemy pool to 5–10 connections.

---

## Phase 1 — Backend Foundation

### Tasks

**1.1 Python Project Setup**
- `backend/requirements.txt` — key dependencies:
  ```
  fastapi>=0.111.0
  uvicorn[standard]>=0.29.0
  python-espncricinfo>=1.0.0
  playwright>=1.44.0
  apscheduler>=3.10.4
  sqlalchemy[asyncio]>=2.0.0
  asyncpg>=0.29.0
  alembic>=1.13.0
  pydantic-settings>=2.2.0
  httpx>=0.27.0
  cachetools>=5.3.0
  slowapi>=0.1.9
  ```
  > `redis` package removed — no longer needed.

**1.2 FastAPI Application Skeleton**
- `app/main.py`: FastAPI instance, router registration, CORS, `/health` endpoint, `lifespan` hook for Playwright + scheduler startup/shutdown
- `app/config.py`: `pydantic-settings` `BaseSettings` — fail fast if `DATABASE_URL` or `SECRET_KEY` is missing
- `app/database.py`: Async SQLAlchemy engine, `get_db` dependency, `pool_size=5`, `pool_pre_ping=True`

**1.3 In-Process Cache Setup**
- `app/cache.py` (replaces `redis_client.py`): Module-level `cachetools` TTL caches:
  ```python
  from cachetools import TTLCache
  import threading

  _lock = threading.Lock()

  live_matches_cache  = TTLCache(maxsize=1,    ttl=25)
  match_cache         = TTLCache(maxsize=500,  ttl=25)
  player_cache        = TTLCache(maxsize=1000, ttl=3600)
  series_cache        = TTLCache(maxsize=200,  ttl=600)
  ```
  - All cache reads/writes go through this module
  - `_lock` prevents race conditions between the scheduler thread and request handlers
  - No TTL key needed for rate limiting — `slowapi` handles that in-process

**1.4 Database Models & Migrations**
- `app/models/db.py`: SQLAlchemy 2.x models — `User`, `UserFavourite`, `MatchSnapshot`
- `alembic init alembic`, configure async `env.py` (`asyncio.run()` wrapper)
- `alembic revision --autogenerate -m "initial schema"` → `alembic upgrade head`

**1.5 Dockerfile & Railway Config**
- `Dockerfile` as per spec (WebKit system libraries + `playwright install webkit`)
- `railway.toml` start command: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Verify local Docker build succeeds: `docker build -t cricwiki-backend .`

**1.6 Pydantic Schemas (Stubs)**
- `app/models/schemas.py`: `LiveMatchResponse`, `MatchDetailResponse`, `ScorecardResponse`, `PlayerResponse`, `SeriesResponse`, `UserRegisterRequest`, `FavouriteRequest`, `FavouriteResponse`

### Risks
- **SQLAlchemy async + Alembic.** `env.py` needs explicit `asyncio.run()` wrapping — silently falls back to sync otherwise.
- **Playwright in Docker.** Pin `playwright==1.44.0`; system library names change between versions. Test the Docker build before deploying.
- **Neon DB cold starts (2–5s).** Health check should test DB connectivity so Railway detects this; `pool_pre_ping=True` handles reconnects.

---

## Phase 2 — Cricket Data Pipeline

### Tasks

**2.1 Playwright Browser Singleton**
- `app/services/cricket.py`: Initialize a single WebKit browser on `app.state.browser` in the `lifespan` startup hook. Never re-launch per request.
- Implement `get_browser()` that checks `browser.is_connected()` and re-launches if disconnected.
- Watchdog: if process memory exceeds 400 MB, gracefully close and re-open the browser.

**2.2 Cricket Service Wrappers**
- `fetch_live_matches() -> list[dict]`
- `fetch_match_detail(match_id, series_id) -> dict`
- `fetch_player(player_id) -> dict`
- `fetch_series(series_id) -> dict`
- All functions catch and log scraping errors, return `None` on failure — scheduler must not crash.

**2.3 Cache Service**
- `app/services/cache.py`: Wrappers over the `cachetools` module in `app/cache.py`:
  ```python
  def get_live_matches() -> list | None:
      with _lock:
          return live_matches_cache.get("live")

  def set_live_matches(data: list) -> None:
      with _lock:
          live_matches_cache["live"] = data

  def get_match(match_id: str) -> dict | None: ...
  def set_match(match_id: str, data: dict) -> None: ...
  # etc.
  ```
- No rate-limit function needed here — handled by `slowapi` in the router layer.

**2.4 APScheduler Setup**
- `app/scheduler.py`: `AsyncIOScheduler`, `poll_live_scores` every 30 seconds
- `poll_live_scores()`:
  1. `fetch_live_matches()`
  2. Compare hash of new data vs. cached — **only write if changed** (avoids redundant Postgres upserts)
  3. `set_live_matches(data)`
  4. For each live match: `fetch_match_detail()` if not already cached
  5. `set_match(match_id, data)` + upsert `match_snapshots` in Postgres
  6. Detect score change → call `notify_subscribers(match)` (stubbed for Phase 4)

**2.5 Score Change Detection**
- Before overwriting the match cache, read the existing cached value and compare `score` fields.
- Store a `_prev_scores: dict[match_id, str]` module-level dict in `scheduler.py` as the change-detection state.
- This is the trigger for WebSocket broadcasts and push notifications.

### Risks
- **Playwright memory on Railway 512 MB** — single biggest operational risk. Browser singleton + watchdog restart is mandatory.
- **ESPNCricinfo Akamai blocking** — implement exponential backoff on 429/503; degrade gracefully to cached data.
- **python-espncricinfo API surface** — validate attribute names against the installed version with exploratory scripts before building wrappers.

---

## Phase 3 — REST API Layer

### Tasks

**3.1 Rate Limiting with slowapi**
- `app/main.py`: Add `slowapi` `Limiter` with in-memory backend (no Redis required):
  ```python
  from slowapi import Limiter
  from slowapi.util import get_remote_address

  limiter = Limiter(key_func=get_remote_address)
  app.state.limiter = limiter
  ```
- Apply `@limiter.limit("60/minute")` to scraping-heavy endpoints.

**3.2 Matches Router** (`app/routers/matches.py`)
- `GET /matches/live`: Read from `live_matches_cache`; fall back to Postgres `match_snapshots` on miss
- `GET /matches/recent`: Query Postgres ordered by `fetched_at DESC`, last 7 days, limit 50
- `GET /matches/{match_id}`: Check `match_cache`; on miss, look up `series_id` from `match_snapshots`, call `fetch_match_detail()`, cache, return
- `GET /matches/{match_id}/scorecard`: Same cache strategy, return scorecard sub-object only

**3.3 Players Router** — `GET /players/{player_id}`: `player_cache` → `fetch_player()` → cache 1 hour → return

**3.4 Series Router** — `GET /series/{series_id}`: `series_cache` → `fetch_series()` → cache 10 min → return

**3.5 Users Router**
- `POST /users/register`: Upsert `User`, return UUID
- `POST /users/{user_id}/favourites`: Insert `UserFavourite`, validate `entity_type ∈ {team, player, series}`
- `DELETE /users/{user_id}/favourites/{entity_id}`: Delete row
- `GET /users/{user_id}/favourites`: Return all rows for user

**3.6 Error Handling**
- Global FastAPI exception handler returning RFC 7807 format for all errors

**3.7 Router Registration**
- Mount all routers under `/api/v1` in `main.py`

**3.8 Tests**
- `pytest` + `httpx.AsyncClient` + `pytest-asyncio`
- No `fakeredis` needed — cachetools is fully in-process and testable directly
- Cover: health check, live matches (cache hit/miss), user CRUD, favourites

### Risks
- **Cache miss storms on cold start.** Add a per-`match_id` asyncio lock in the router to prevent thundering herd when the scheduler hasn't run yet.
- **`series_id` required for match detail.** Store `series_id` in `match_snapshots` (already in schema) so clients don't need to provide it.

---

## Phase 4 — WebSocket & Real-Time Engine

### Tasks

**4.1 Connection Manager** (`app/websocket/manager.py`)
- `ConnectionManager` with `dict[match_id, set[WebSocket]]`
- `connect()`, `disconnect()`, `broadcast()` — use `asyncio.gather(*[ws.send_json(msg) for ws in subscribers.copy()])` to handle mid-broadcast disconnects safely

**4.2 WebSocket Route**
- `wss://<host>/ws/scores` — subscribe/unsubscribe JSON protocol as per spec
- 30-second server-side ping to keep Railway proxy alive (proxy drops idle connections at 60s)

**4.3 Wire Scheduler → Broadcasts**
- In `poll_live_scores()`, after score change detection, call `manager.broadcast(match_id, payload)` with the spec's `score_update` format

**4.4 JWT Authentication**
- Accept token as query param: `wss://host/ws/scores?token=...`
- Unauthenticated connections permitted for read-only score viewing (lower barrier)

**4.5 Mobile WebSocket Hook** (`mobile/hooks/useWebSocket.ts`)
- `useWebSocket(matchId)` with connection lifecycle in `useEffect`
- Reconnect with exponential backoff
- Merge incoming `score_update` messages into TanStack Query cache via `queryClient.setQueryData`

### Risks
- **Railway 60s proxy timeout** — client 30s heartbeat is mandatory.
- **Single-process WS state** — `ConnectionManager` is in-memory; horizontal scaling not possible. Fine for single Railway instance; document as known constraint.

---

## Phase 5 — Mobile App Foundation *(parallel with Phases 1–4)*

### Tasks

**5.1 Expo Project Init**
- `npx create-expo-app mobile --template blank-typescript`
- Install spec dependencies: `expo-router`, `expo-notifications`, `@tanstack/react-query`, `axios`, `zustand`, `nativewind`, `react-native-widget-extension`
- Configure `app.json`, run `eas init`, create `eas.json` with `development`/`preview`/`production` profiles

**5.2 Expo Router Layout**
- `app/_layout.tsx`: Root layout with `QueryClientProvider`, `GestureHandlerRootView`
- `app/(tabs)/_layout.tsx`: Four tabs — Live, Scores, Series, Profile

**5.3 API Client** (`services/api.ts`)
- `axios` instance with `baseURL` from `EXPO_PUBLIC_API_URL`
- Request interceptor: attach user UUID header from AsyncStorage
- Response interceptor: normalize RFC 7807 errors into typed `ApiError`

**5.4 Zustand Store** (`store/userStore.ts`)
- Persisted to AsyncStorage: `userId`, `expoPushToken`, `favourites`, `notificationPreferences`

**5.5 TanStack Query Config**
- `staleTime: 25_000`, `refetchInterval: 30_000` for live queries, `retry: 2`

**5.6 Push Token Registration**
- On first launch: request permissions → get Expo push token → `POST /users/register` → store `userId`

### Risks
- **`react-native-widget-extension` + Expo SDK 51 compatibility** — validate before committing; trigger an EAS dev build early.
- **NativeWind v4 config** — follow v4 docs exactly; v2/v3 Babel/Metro patterns don't apply.

---

## Phase 6 — Mobile Core Screens

### Tasks

**6.1 Shared Components** (build first — reused everywhere)
- `LiveBadge.tsx`, `MatchSummaryCard.tsx`, `ScoreCard.tsx`, `BatsmanRow.tsx`, `BowlerRow.tsx`

**6.2 Data Hooks**
- `hooks/useMatches.ts`: `useLiveMatches()`, `useRecentMatches()`, `useMatchDetail(matchId, seriesId)`, `useMatchScorecard(matchId, seriesId)`
- `hooks/usePlayer.ts`: `usePlayer(playerId)`
- `hooks/useWebSocket.ts`: (from Phase 4.5)

**6.3 Screens**
- **Live tab** (`index.tsx`): `FlatList` of `MatchSummaryCard` + `LiveBadge` + pull-to-refresh
- **Scores tab** (`scores.tsx`): `SectionList` grouped by date
- **Series tab** (`series.tsx`): List of active series from live match data
- **Match Detail** (`match/[id].tsx`): Team scores, WS live updates, tabbed scorecard (batting/bowling/FoW), Add to Favourites
- **Player Profile** (`player/[id].tsx`): Career stats, recent form, Add to Favourites
- **Profile tab** (`profile.tsx`): Favourites list, notification toggles per favourite

### Risks
- **WS + TanStack Query merging** — `score_update` is a partial payload; implement a merge function rather than replace to preserve full scorecard detail.
- **Deep link routing** — pass `series_id` as a search param: `<Link href={`/match/${id}?series_id=${seriesId}`}>`.

---

## Phase 7 — Push Notifications

### Tasks

**7.1 Notification Service** (`app/services/notifications.py`)
- `send_push(token, title, body, data)`: POST to Expo Push API via `httpx`
- `send_bulk_push(tokens, ...)`: batched up to 100 per request
- Handle `DeviceNotRegistered` receipts — delete stale tokens from DB

**7.2 Notification Triggers in Scheduler**
- Extend `poll_live_scores()` to detect: match started, wicket, half-century/century, match result
- Fan-out query: find users with the relevant team/player in `user_favourites`, collect `expo_push_token`
- Add index: `CREATE INDEX ON user_favourites(entity_type, entity_id)`

**7.3 Mobile Notification Handling**
- `Notifications.setNotificationHandler` in root layout
- Foreground banner + background tap deep-linking via Expo Router

**7.4 Receipt Checking**
- APScheduler job every 10 minutes to check Expo push receipts, clean up invalid tokens

### Risks
- **APNs push certificate** — configure in Expo dashboard during Phase 0, not at the last minute.
- **Fan-out query cost** — index on `user_favourites(entity_type, entity_id)` is mandatory before Phase 7.

---

## Phase 8 — Home Screen Widgets

### Tasks

**8.1 Setup**
- Add `react-native-widget-extension` to `app.json` plugins
- EAS dev build required — Expo Go will not work: `eas build --profile development --platform ios`

**8.2 iOS Widget (WidgetKit)**
- `widgets/ios/CricketWidget.swift`: Three sizes (small/medium/large) reading from App Group shared container
- RN side writes compact JSON to shared container on every WS message
- Call `WidgetKit.reloadTimelines()` from RN to force immediate refresh

**8.3 Android Widget**
- `widgets/android/CricketWidgetProvider.kt`: Reads from SharedPreferences (written by RN bridge)
- FCM data messages supplement the 30-minute Android system minimum interval for live updates

**8.4 Compact Widget Payload**
```json
{
  "matches": [
    { "id": "...", "teams": ["IND", "AUS"], "score": "142/3", "overs": "17.2", "status": "live" }
  ]
}
```
Written to shared storage after every WS `score_update` or TanStack Query refetch.

### Risks
- **`react-native-widget-extension` maturity** — if incompatible with Expo 51, fall back to a pure Swift/Kotlin widget alongside the RN app.
- **iOS App Group entitlement** — must be configured in Apple Developer portal before the first EAS build. Misconfiguration causes silent stale-data with no errors.
- **Widget memory limit** — iOS kills widgets over 30 MB; keep Swift code minimal.

---

## Phase 9 — Deployment & Hardening

### Tasks

**9.1 Railway Production Deploy**
- Start command in `railway.toml`: `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Set env vars in Railway dashboard: `DATABASE_URL`, `SECRET_KEY`, `EXPO_ACCESS_TOKEN`
- Verify `/health` returns 200 and tests DB connectivity

**9.2 Railway Sleep Mitigation**
- GitHub Actions workflow pinging `/health` every 5 minutes

**9.3 Logging & Observability**
- Structured JSON logging in all service functions
- Sentry SDK (free tier) on backend and mobile

**9.4 Security Checklist**
- CORS restricted to production origins
- `SECRET_KEY` not in repo
- `TrustedHostMiddleware` to prevent host header injection
- Validate user UUIDs in route params against JWT claim

**9.5 Mobile Preview Build**
- `eas build --platform all --profile preview`
- TestFlight (iOS) + APK direct distribution (Android)
- Confirm all API URLs point to Railway, not localhost

### Risks
- **Playwright cold start vs Railway health check** — health check must only test DB connectivity, not trigger a live scrape. Otherwise cold starts fail the 30s health check and cause a restart loop.

---

## Phase 10 — Production Release

### Tasks
- App Store assets: screenshots (6.5" + 5.5"), description, keywords, privacy policy URL
- `eas build --platform all --profile production` → `eas submit --platform all`
- Confirm APNs push key and App Group entitlement in provisioning profile
- Confirm FCM `google-services.json` for Android production

**Post-release monitoring:**
- Railway logs: scraping errors, memory spikes, 5xx rate
- Neon DB storage: alert at 0.4 GB (free tier cap 0.5 GB)
- `eas update` for JS-only hotfixes (bypass App Store review)

---

## Technology Stack (Revised)

| Layer | Technology | Cost |
|---|---|---|
| Mobile | React Native + Expo SDK 51+ | Free |
| Home widgets | react-native-widget-extension | Free |
| Push notifications | Expo Notifications | Free |
| Backend | FastAPI (Python 3.11+) | Free |
| Background jobs | APScheduler 3.x | Free |
| Cricket data | python-espncricinfo (Playwright/WebKit) | Free |
| **Cache** | **cachetools (in-process TTLCache)** | **Free** |
| **Rate limiting** | **slowapi (in-memory)** | **Free** |
| Database | Neon DB (PostgreSQL 16) | Free |
| ORM | SQLAlchemy 2.x + Alembic | Free |
| Backend hosting | Railway (500 hrs/month) | Free |
| App builds | Expo EAS (30 builds/month) | Free |
| App distribution | App Store + Play Store | $99/yr + $25 one-time |

> Upstash Redis removed entirely. cachetools + slowapi cover all caching and rate-limiting needs with zero external dependencies and no command-count limits.

---

## Consolidated Risk Register

| Risk | Severity | Mitigation |
|---|---|---|
| Playwright memory exhaustion on Railway 512 MB | High | Browser singleton; watchdog restart at 400 MB |
| ESPNCricinfo Akamai blocking | High | Exponential backoff; serve stale cache on failure |
| react-native-widget-extension Expo 51 compatibility | Medium | Validate in Phase 5; pure-native fallback plan |
| Railway WebSocket proxy timeout (60s idle) | Medium | Client 30s heartbeat ping |
| Neon DB cold start latency (2–5s) | Medium | `pool_pre_ping=True`; health check warms connection |
| iOS App Group entitlement misconfiguration | Medium | Configure in Apple Developer portal before first EAS build |
| ESPNCricinfo HTML changes breaking scraper | Low-ongoing | Pin `python-espncricinfo` version; regression tests |
