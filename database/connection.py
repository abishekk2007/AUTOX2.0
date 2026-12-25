"""Reusable SQLAlchemy engine, pooling, and session management for AUTOX 2.0."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator, Optional

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import QueuePool

from database.config import DatabaseConfig, load_database_config

logger = logging.getLogger(__name__)


class DatabaseConnectionError(RuntimeError):
    """Raised when a PostgreSQL connection or health check fails."""


class DatabaseManager:
    """Manages a SQLAlchemy Engine with connection pooling and Session lifecycle."""

    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._engine: Optional[Engine] = None
        self._session_factory: Optional[sessionmaker[Session]] = None

    @property
    def config(self) -> DatabaseConfig:
        return self._config

    @property
    def engine(self) -> Engine:
        """Lazily initialize and return the pooled SQLAlchemy Engine."""
        if self._engine is None:
            self._engine = create_engine(
                self._config.build_url(),
                poolclass=QueuePool,
                pool_size=self._config.pool_size,
                max_overflow=self._config.max_overflow,
                pool_timeout=self._config.pool_timeout,
                pool_recycle=self._config.pool_recycle,
                pool_pre_ping=True,
                echo=self._config.echo,
            )
            logger.info("Initialized SQLAlchemy engine for %s", self._config.masked_url())
        return self._engine

    @property
    def session_factory(self) -> sessionmaker[Session]:
        """Return the configured sessionmaker bound to the engine."""
        if self._session_factory is None:
            self._session_factory = sessionmaker(
                bind=self.engine,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
            )
        return self._session_factory

    @contextmanager
    def session(self) -> Generator[Session, None, None]:
        """Provide a transactional SQLAlchemy session with automatic rollback on error."""
        db_session = self.session_factory()
        try:
            yield db_session
            db_session.commit()
        except SQLAlchemyError as exc:
            db_session.rollback()
            logger.error("Database session error on %s: %s", self._config.masked_url(), exc)
            raise DatabaseConnectionError(
                f"Database session failed for {self._config.masked_url()}."
            ) from exc
        except Exception:
            db_session.rollback()
            raise
        finally:
            db_session.close()

    def check_connection(self) -> bool:
        """Execute SELECT 1 against PostgreSQL to verify live connectivity."""
        try:
            with self.engine.connect() as conn:
                result = conn.execute(text("SELECT 1")).scalar_one()
                return result == 1
        except SQLAlchemyError as exc:
            logger.error("PostgreSQL connectivity check failed for %s: %s", self._config.masked_url(), exc)
            raise DatabaseConnectionError(
                f"Failed to connect to PostgreSQL at {self._config.masked_url()}."
            ) from exc

    def dispose(self) -> None:
        """Close all pooled connections and reset the engine."""
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
            self._session_factory = None
            logger.info("Disposed SQLAlchemy engine for %s", self._config.masked_url())


_default_manager: Optional[DatabaseManager] = None


def get_db_manager(config: Optional[DatabaseConfig] = None) -> DatabaseManager:
    """Return a singleton DatabaseManager or initialize one from environment config."""
    global _default_manager
    if config is not None:
        return DatabaseManager(config)
    if _default_manager is None:
        _default_manager = DatabaseManager(load_database_config())
    return _default_manager


@contextmanager
def get_db_session() -> Generator[Session, None, None]:
    """Convenience context manager yielding a session from the default DatabaseManager."""
    manager = get_db_manager()
    with manager.session() as session:
        yield session


def check_database_connection() -> bool:
    """Verify live PostgreSQL connectivity using the default DatabaseManager."""
    return get_db_manager().check_connection()
