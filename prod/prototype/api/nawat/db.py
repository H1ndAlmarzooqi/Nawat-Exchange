"""PostgreSQL access: one pool per process, schema applied at start."""

from pathlib import Path

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .config import settings

_pool = None


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(settings.dsn, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True)
    return _pool


def close_pool() -> None:
    """Stop the pool's threads at shutdown."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def apply_schema():
    sql = (Path(__file__).parent / "schema.sql").read_text()
    with psycopg.connect(settings.dsn, autocommit=True) as c:
        c.execute("SELECT pg_advisory_lock(4242)")
        c.execute(sql)
        c.execute("SELECT pg_advisory_unlock(4242)")


def audit(cur, actor, action, obj, detail=None):
    cur.execute(
        "INSERT INTO audit_log (actor, action, object, detail) VALUES (%s, %s, %s, %s)",
        (actor, action, obj, Jsonb(detail) if detail is not None else None),
    )
