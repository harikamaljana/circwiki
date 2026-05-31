from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.database import AsyncSessionLocal
from app.routers import matches, players, series, users


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Phase 2: Playwright browser init and scheduler start go here
    yield
    # Phase 2: Playwright browser close and scheduler shutdown go here


app = FastAPI(title="CricWiki API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Tightened to specific origins in Phase 9
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(matches.router, prefix="/api/v1")
app.include_router(players.router, prefix="/api/v1")
app.include_router(series.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")


@app.get("/health")
async def health():
    db_status = "ok"
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"
    return {"status": "ok", "database": db_status}
