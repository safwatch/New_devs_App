import asyncio
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
import logging
from ..config import settings

logger = logging.getLogger(__name__)

class DatabasePool:
    def __init__(self):
        self.engine = None
        self.session_factory = None

    @staticmethod
    def _build_async_database_url() -> str:
        raw_url = getattr(settings, "database_url", None)
        if raw_url:
            if raw_url.startswith("postgresql+asyncpg://"):
                return raw_url
            if raw_url.startswith("postgresql://"):
                return raw_url.replace("postgresql://", "postgresql+asyncpg://", 1)
            if raw_url.startswith("postgres://"):
                return raw_url.replace("postgres://", "postgresql+asyncpg://", 1)
            return raw_url

        user = getattr(settings, "supabase_db_user", "postgres")
        password = getattr(settings, "supabase_db_password", "postgres")
        host = getattr(settings, "supabase_db_host", "db")
        port = getattr(settings, "supabase_db_port", 5432)
        name = getattr(settings, "supabase_db_name", "propertyflow")
        return f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{name}"

    async def initialize(self):
        """Initialize database connection pool (idempotent)."""
        if self.session_factory is not None:
            return
        try:
            database_url = self._build_async_database_url()

            self.engine = create_async_engine(
                database_url,
                pool_size=20,  # Number of connections to maintain
                max_overflow=30,  # Additional connections when needed
                pool_pre_ping=True,  # Validate connections
                pool_recycle=3600,  # Recycle connections every hour
                echo=False  # Set to True for SQL debugging
            )

            self.session_factory = async_sessionmaker(
                bind=self.engine,
                class_=AsyncSession,
                expire_on_commit=False
            )

            logger.info("✅ Database connection pool initialized")

        except Exception as e:
            logger.error(f"❌ Database pool initialization failed: {e}")
            self.engine = None
            self.session_factory = None
    
    async def close(self):
        """Close database connections"""
        if self.engine:
            await self.engine.dispose()
    
    @asynccontextmanager
    async def get_session(self):
        """Get database session from pool"""
        if not self.session_factory:
            raise Exception("Database pool not initialized")
        async with self.session_factory() as session:
            yield session

# Global database pool instance
db_pool = DatabasePool()

async def get_db_session() -> AsyncSession:
    """Dependency to get database session"""
    async with db_pool.get_session() as session:
        yield session
