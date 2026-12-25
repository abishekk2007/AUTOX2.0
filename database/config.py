"""Environment-based database configuration for AUTOX 2.0."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url


class DatabaseConfigurationError(ValueError):
    """Raised when required database configuration is missing or invalid."""


def _parse_int(value: str, name: str, minimum: int = 0) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise DatabaseConfigurationError(
            f"Environment variable '{name}' must be an integer, got '{value}'."
        ) from exc
    if parsed < minimum:
        raise DatabaseConfigurationError(
            f"Environment variable '{name}' must be >= {minimum}, got {parsed}."
        )
    return parsed


def _parse_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class DatabaseConfig:
    """Immutable PostgreSQL and SQLAlchemy pool configuration."""

    host: str
    port: int
    database: str
    username: str
    password: str
    pool_size: int = 5
    max_overflow: int = 10
    pool_timeout: int = 30
    pool_recycle: int = 1800
    echo: bool = False
    driver: str = "postgresql+psycopg"
    query: Mapping[str, str | tuple[str, ...]] = field(default_factory=dict)

    def build_url(self) -> URL:
        """Build a SQLAlchemy URL object safely without string interpolation."""
        return URL.create(
            drivername=self.driver,
            username=self.username,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
            query=dict(self.query),
        )

    def masked_url(self) -> str:
        """Return a connection string safe for logging with the password redacted."""
        return self.build_url().render_as_string(hide_password=True)


def load_database_config(env_path: Optional[Path | str] = None) -> DatabaseConfig:
    """Load and validate PostgreSQL configuration from environment variables.

    Args:
        env_path: Optional explicit path to a .env file. If omitted, searches
            for a .env file in the project root / current working directory.

    Raises:
        DatabaseConfigurationError: If required variables are missing or invalid.
    """
    if env_path is not None:
        load_dotenv(dotenv_path=Path(env_path), override=False)
    else:
        project_root_env = Path(__file__).resolve().parent.parent / ".env"
        if project_root_env.is_file():
            load_dotenv(dotenv_path=project_root_env, override=False)
        else:
            load_dotenv(override=False)

    pool_size = _parse_int(os.getenv("DB_POOL_SIZE", "5"), "DB_POOL_SIZE", minimum=1)
    max_overflow = _parse_int(os.getenv("DB_MAX_OVERFLOW", "10"), "DB_MAX_OVERFLOW", minimum=0)
    pool_timeout = _parse_int(os.getenv("DB_POOL_TIMEOUT", "30"), "DB_POOL_TIMEOUT", minimum=1)
    pool_recycle = _parse_int(os.getenv("DB_POOL_RECYCLE", "1800"), "DB_POOL_RECYCLE", minimum=-1)
    echo = _parse_bool(os.getenv("DB_ECHO", "false"))

    raw_database_url = os.getenv("DATABASE_URL", "").strip()
    explicit_db_vars = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    conflicting_vars = [var for var in explicit_db_vars if os.getenv(var, "").strip()]
    if raw_database_url:
        if conflicting_vars:
            raise DatabaseConfigurationError(
                "Conflicting database configuration: DATABASE_URL cannot be combined with "
                f"{', '.join(conflicting_vars)}. Configure either DATABASE_URL or DB_* variables."
            )
        try:
            parsed = make_url(raw_database_url)
        except Exception as exc:
            raise DatabaseConfigurationError("DATABASE_URL is malformed.") from exc

        driver = parsed.drivername
        if driver in {"postgres", "postgresql"}:
            driver = "postgresql+psycopg"
        elif not driver.startswith("postgresql"):
            raise DatabaseConfigurationError(
                f"Unsupported DATABASE_URL dialect '{driver}'. Expected PostgreSQL."
            )

        if not parsed.host or not parsed.database or not parsed.username or not parsed.password:
            raise DatabaseConfigurationError(
                "DATABASE_URL must include username, password, host, and database name."
            )
        if parsed.password == "CHANGE_ME_LOCAL_DB_PASSWORD":
            raise DatabaseConfigurationError(
                "DATABASE_URL still uses the placeholder password."
            )

        return DatabaseConfig(
            host=parsed.host,
            port=parsed.port or 5432,
            database=parsed.database,
            username=parsed.username,
            password=parsed.password,
            pool_size=pool_size,
            max_overflow=max_overflow,
            pool_timeout=pool_timeout,
            pool_recycle=pool_recycle,
            echo=echo,
            driver=driver,
            query=dict(parsed.query),
        )

    required_vars = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [var for var in required_vars if not os.getenv(var, "").strip()]
    if missing:
        raise DatabaseConfigurationError(
            f"Missing required database environment variable(s): {', '.join(missing)}. "
            "Ensure .env is configured from .env.example."
        )

    host = os.environ["DB_HOST"].strip()
    port = _parse_int(os.environ["DB_PORT"].strip(), "DB_PORT", minimum=1)
    database = os.environ["DB_NAME"].strip()
    username = os.environ["DB_USER"].strip()
    password = os.environ["DB_PASSWORD"]

    if password == "CHANGE_ME_LOCAL_DB_PASSWORD":
        raise DatabaseConfigurationError(
            "DB_PASSWORD still uses the placeholder value. Set a real local password in .env."
        )

    return DatabaseConfig(
        host=host,
        port=port,
        database=database,
        username=username,
        password=password,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=pool_timeout,
        pool_recycle=pool_recycle,
        echo=echo,
    )
