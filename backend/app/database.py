from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings

# asyncpg uses ssl=require; Neon DB connection strings use sslmode=require (psycopg format)
_db_url = settings.database_url.replace("sslmode=require", "ssl=require")

engine = create_async_engine(
    _db_url,
    pool_size=3,
    max_overflow=0,
    pool_pre_ping=True,
)

AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db():
    async with AsyncSessionLocal() as session:
        yield session
