"""Database backend abstraction supporting SQLite (local) and PostgreSQL (production).

Translates `?` parameterized placeholders cleanly for psycopg when connected to
PostgreSQL and manages atomic transactions with automatic rollback on errors.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

from config.settings import DATABASE_PATH, get_config_value, get_database_url


def is_postgres_url(db_url: str) -> bool:
    return bool(db_url and db_url.strip().startswith(("postgres://", "postgresql://")))


def adapt_query(sql: str, backend: str) -> str:
    """Convert SQLite `?` placeholders to PostgreSQL `%s` placeholders."""
    if backend == "postgres":
        return sql.replace("?", "%s")
    return sql


class DBWrapper:
    """Unified cursor/execution wrapper over SQLite or PostgreSQL connections."""

    def __init__(self, conn: Any, backend: str) -> None:
        self.conn = conn
        self.backend = backend

    def execute(self, sql: str, params: Tuple[Any, ...] = ()) -> Any:
        adapted = adapt_query(sql, self.backend)
        if self.backend == "postgres":
            cur = self.conn.cursor()
            cur.execute(adapted, params)
            return cur
        return self.conn.execute(adapted, params)

    def fetchone(self, sql: str, params: Tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        cur = self.execute(sql, params)
        row = cur.fetchone()
        if row is None:
            return None
        return dict(row)

    def fetchall(self, sql: str, params: Tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        cur = self.execute(sql, params)
        rows = cur.fetchall()
        return [dict(r) for r in rows]


@contextmanager
def get_db_session(
    db_path: Path = DATABASE_PATH,
    database_url: Optional[str] = None,
) -> Iterator[DBWrapper]:
    """Open an atomic transaction on PostgreSQL (when configured) or SQLite."""
    url = database_url if database_url is not None else get_database_url()
    if is_postgres_url(url):
        import psycopg
        from psycopg.rows import dict_row

        conn = psycopg.connect(url, row_factory=dict_row)
        try:
            yield DBWrapper(conn, "postgres")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    else:
        if get_config_value("APP_ENV", "local").strip().lower() == "production":
            raise RuntimeError(
                "SQLite fallback is strictly forbidden in production (`APP_ENV=production`). "
                "Configure a reachable PostgreSQL `DATABASE_URL`."
            )
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield DBWrapper(conn, "sqlite")
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
