"""Automated tests for AUTOX 2.0 database configuration and PostgreSQL connectivity."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.pool import QueuePool

from database.config import DatabaseConfig, DatabaseConfigurationError, load_database_config
from database.connection import DatabaseConnectionError, DatabaseManager


def _set_valid_env(monkeypatch: pytest.MonkeyPatch, password: str = "s3cr3t!Pass#1") -> None:
    monkeypatch.setenv("DB_HOST", "localhost")
    monkeypatch.setenv("DB_PORT", "5432")
    monkeypatch.setenv("DB_NAME", "autox_v2_dev")
    monkeypatch.setenv("DB_USER", "autox_dev")
    monkeypatch.setenv("DB_PASSWORD", password)
    monkeypatch.setenv("DB_POOL_SIZE", "4")
    monkeypatch.setenv("DB_MAX_OVERFLOW", "8")
    monkeypatch.setenv("DB_POOL_TIMEOUT", "15")
    monkeypatch.setenv("DB_POOL_RECYCLE", "900")
    monkeypatch.setenv("DB_ECHO", "false")


def test_load_database_config_valid(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _set_valid_env(monkeypatch)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    cfg = load_database_config(env_path=empty_env)

    assert cfg.host == "localhost"
    assert cfg.port == 5432
    assert cfg.database == "autox_v2_dev"
    assert cfg.username == "autox_dev"
    assert cfg.password == "s3cr3t!Pass#1"
    assert cfg.pool_size == 4
    assert cfg.max_overflow == 8
    assert cfg.pool_timeout == 15
    assert cfg.pool_recycle == 900
    assert cfg.echo is False


def test_masked_url_redacts_password(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    secret = "SuperSecretPassword_99!"
    _set_valid_env(monkeypatch, password=secret)
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    cfg = load_database_config(env_path=empty_env)
    masked = cfg.masked_url()

    assert secret not in masked
    assert "autox_dev" in masked
    assert "autox_v2_dev" in masked


def test_missing_required_env_raises(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(var, raising=False)

    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(DatabaseConfigurationError, match="Missing required database environment"):
        load_database_config(env_path=empty_env)


def test_placeholder_password_rejected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _set_valid_env(monkeypatch, password="CHANGE_ME_LOCAL_DB_PASSWORD")
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(DatabaseConfigurationError, match="placeholder"):
        load_database_config(env_path=empty_env)


def test_invalid_port_rejected(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _set_valid_env(monkeypatch)
    monkeypatch.setenv("DB_PORT", "not_a_number")
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(DatabaseConfigurationError, match="DB_PORT"):
        load_database_config(env_path=empty_env)


def test_database_url_neon_ssl_normalization(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for var in ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://autox_dev:NeonSecret99!@ep-test-1234.us-east-2.aws.neon.tech/autox2_dev?sslmode=require",
    )
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    cfg = load_database_config(env_path=empty_env)
    assert cfg.driver == "postgresql+psycopg"
    assert cfg.host == "ep-test-1234.us-east-2.aws.neon.tech"
    assert cfg.database == "autox2_dev"
    assert dict(cfg.query).get("sslmode") == "require"
    assert "NeonSecret99!" not in cfg.masked_url()


def test_conflicting_database_url_and_db_vars_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _set_valid_env(monkeypatch)
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://autox_dev:NeonSecret99!@ep-test-1234.us-east-2.aws.neon.tech/autox2_dev?sslmode=require",
    )
    empty_env = tmp_path / ".env"
    empty_env.write_text("", encoding="utf-8")

    with pytest.raises(DatabaseConfigurationError, match="Conflicting database configuration"):
        load_database_config(env_path=empty_env)


def test_engine_uses_queue_pool_settings() -> None:
    cfg = DatabaseConfig(
        host="localhost",
        port=5432,
        database="autox_v2_dev",
        username="autox_dev",
        password="dummy_password",
        pool_size=3,
        max_overflow=6,
        pool_timeout=20,
        pool_recycle=600,
    )
    manager = DatabaseManager(cfg)
    try:
        engine = manager.engine
        assert isinstance(engine.pool, QueuePool)
        assert engine.pool.size() == 3
        assert engine.pool._max_overflow == 6
        assert engine.pool._timeout == 20
        assert engine.pool._recycle == 600
        assert engine.pool._pre_ping is True
    finally:
        manager.dispose()


def test_connection_failure_raises_sanitized_error() -> None:
    secret = "DoNotLeakThisSecret!"
    cfg = DatabaseConfig(
        host="127.0.0.1",
        port=59999,
        database="nonexistent_db",
        username="autox_dev",
        password=secret,
        pool_timeout=2,
    )
    manager = DatabaseManager(cfg)
    try:
        with pytest.raises(DatabaseConnectionError) as exc_info:
            manager.check_connection()
        assert secret not in str(exc_info.value)
    finally:
        manager.dispose()


def test_live_postgresql_select_1() -> None:
    """Verify real local PostgreSQL connectivity using .env configuration."""
    project_root = Path(__file__).resolve().parent.parent
    env_file = project_root / ".env"
    if not env_file.is_file():
        pytest.fail(".env file is not configured yet in project root.")

    cfg = load_database_config(env_path=env_file)
    manager = DatabaseManager(cfg)
    try:
        assert manager.check_connection() is True
        with manager.session() as session:
            value = session.execute(text("SELECT 1")).scalar_one()
            assert value == 1
    finally:
        manager.dispose()
