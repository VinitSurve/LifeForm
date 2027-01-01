"""Optional Amazon RDS / PostgreSQL connection configuration and read-only health diagnostics.

LIFEFORM keeps Supabase Auth + local encrypted device vaults active by default.
When DATABASE_URL is configured (for example pointing to Amazon RDS PostgreSQL),
this module validates connectivity and reports status without logging credentials.
"""

from dataclasses import dataclass
from urllib.parse import urlparse

from app.core.config import Settings


@dataclass(frozen=True)
class DatabaseHealthStatus:
    configured: bool
    reachable: bool
    dialect: str
    host_redacted: str | None
    detail: str


def _redact_host(database_url: str) -> str | None:
    try:
        parsed = urlparse(database_url)
        return parsed.hostname or None
    except Exception:
        return None


def check_database_health(settings: Settings, timeout_seconds: int = 3) -> DatabaseHealthStatus:
    dsn = settings.database_url.strip()
    if not dsn:
        return DatabaseHealthStatus(
            configured=False,
            reachable=False,
            dialect="postgresql",
            host_redacted=None,
            detail="DATABASE_URL not configured; running local-first / Supabase preferences mode.",
        )

    host = _redact_host(dsn)
    try:
        import psycopg  # type: ignore[import-untyped]

        with psycopg.connect(dsn, connect_timeout=timeout_seconds) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return DatabaseHealthStatus(
            configured=True,
            reachable=True,
            dialect="postgresql",
            host_redacted=host,
            detail="PostgreSQL connection verified.",
        )
    except Exception as exc:
        # Never echo connection strings or credentials in error messages
        return DatabaseHealthStatus(
            configured=True,
            reachable=False,
            dialect="postgresql",
            host_redacted=host,
            detail=f"PostgreSQL connection failed ({type(exc).__name__}).",
        )
