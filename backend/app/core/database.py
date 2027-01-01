"""PostgreSQL / Always-Free DynamoDB connection management and health diagnostics."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import Any, Iterator

import boto3
from botocore.config import Config

try:
    from psycopg_pool import ConnectionPool
except ImportError:  # Lightweight Lambda runtime using DynamoDB Always Free
    ConnectionPool = Any  # type: ignore[assignment,misc]

from app.core.config import Settings

_POOL_LOCK = Lock()
_POOLS: dict[tuple[str, int, int], Any] = {}


@dataclass(frozen=True)
class DatabaseHealthStatus:
    configured: bool
    reachable: bool
    dialect: str
    pool_active: bool
    detail: str


def get_connection_pool(settings: Settings) -> Any | None:
    dsn = settings.database_url.strip()
    if not dsn or ConnectionPool is Any:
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
        raise RuntimeError("DATABASE_URL is not configured or psycopg_pool unavailable.")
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
    backend = settings.resolved_db_backend
    if backend == "none":
        return DatabaseHealthStatus(
            configured=False,
            reachable=False,
            dialect="local_vault",
            pool_active=False,
            detail="Remote persistence not configured; running local encrypted vault mode.",
        )

    if backend == "dynamodb":
        table_name = settings.dynamodb_account_table.strip()
        try:
            client = boto3.client(
                "dynamodb",
                region_name=settings.aws_region,
                config=Config(connect_timeout=4, read_timeout=6, retries={"max_attempts": 2}),
            )
            desc = client.describe_table(TableName=table_name)["Table"]
            return DatabaseHealthStatus(
                configured=True,
                reachable=desc.get("TableStatus") == "ACTIVE",
                dialect="dynamodb_always_free",
                pool_active=False,
                detail=f"DynamoDB table status: {desc.get('TableStatus', 'UNKNOWN')}.",
            )
        except Exception as exc:
            return DatabaseHealthStatus(
                configured=True,
                reachable=False,
                dialect="dynamodb_always_free",
                pool_active=False,
                detail=f"DynamoDB check failed ({type(exc).__name__}).",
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
