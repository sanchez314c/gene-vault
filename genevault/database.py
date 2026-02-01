from sqlalchemy import create_engine, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from genevault.config import settings


def _set_sqlite_pragma(dbapi_conn, connection_record):
    """Enable WAL mode and set busy timeout for SQLite connections."""
    cursor = dbapi_conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


# Async engine for the main app database
async_engine = create_async_engine(
    settings.db_url,
    echo=False,
    connect_args={"check_same_thread": False},
    pool_size=1,
    max_overflow=4,
    pool_pre_ping=True,
)

# Apply WAL pragma to every new connection
event.listen(async_engine.sync_engine, "connect", _set_sqlite_pragma)

async_session_factory = async_sessionmaker(
    async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# Sync engine for ClinVar lookups (read-only)
clinvar_engine = create_engine(
    settings.clinvar_db_url,
    echo=False,
    connect_args={"check_same_thread": False},
)


async def init_db() -> None:
    """Create all tables in the app database if they don't exist."""
    from genevault.models import Base

    db_path = settings.BASE_DIR / settings.DB_PATH
    db_path.parent.mkdir(parents=True, exist_ok=True)

    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def get_db():
    """FastAPI dependency that yields an async database session."""
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
