"""Amazon RDS PostgreSQL connection pooling and health diagnostics (psycopg_pool)."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import Iterator

from psycopg_pool import ConnectionPool

from app.core.config import Settings

_POOL_LOCK = Lock()
_POOLS: dict[tuple[str, int, int], ConnectionPool] = {}


@dataclass(frozen=True)
class DatabaseHealthStatus:
    configured: bool
    reachable: bool
    dialect: str
    pool_active: bool
    detail: str


def get_connection_pool(settings: Settings) -> ConnectionPool | None:
    dsn = settings.database_url.strip()
    if not dsn:
        return None
    key = (dsn, settings.db_pool_min_size, settings.db_pool_max_size)
    with _POOL_LOCK:
        pool = _POOLS.get(key)
        if pool is None:
            pool = ConnectionPool(
                conninfo=dsn,
                min_size=settings.db_pool_min_size,
                max_size=settings.db_pool_max_size,
                timeout=5.0,
                open=True,
                kwargs={"autocommit": False},
            )
            _POOLS[key] = pool
        return pool


@contextmanager
def get_db_connection(settings: Settings) -> Iterator:
    pool = get_connection_pool(settings)
    if pool is None:
        raise RuntimeError("DATABASE_URL is not configured.")
    with pool.connection() as conn:
        yield conn


def close_all_pools() -> None:
    with _POOL_LOCK:
        for pool in _POOLS.values():
            try:
                pool.close()
            except Exception:
                pass
        _POOLS.clear()


def check_database_health(settings: Settings) -> DatabaseHealthStatus:
    dsn = settings.database_url.strip()
    if not dsn:
        return DatabaseHealthStatus(
            configured=False,
            reachable=False,
            dialect="postgresql",
            pool_active=False,
            detail="DATABASE_URL not configured; running local encrypted vault mode.",
        )

    try:
        with get_db_connection(settings) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return DatabaseHealthStatus(
            configured=True,
            reachable=True,
            dialect="postgresql",
            pool_active=True,
            detail="PostgreSQL connection pool verified.",
        )
    except Exception as exc:
        return DatabaseHealthStatus(
            configured=True,
            reachable=False,
            dialect="postgresql",
            pool_active=False,
            detail=f"PostgreSQL connection failed ({type(exc).__name__}).",
        )
