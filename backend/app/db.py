"""PostgreSQL access (run history, students, attendance, marks, notices, health, audit log)."""
import json
import os
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


def dsn() -> str:
    return (f"host={os.getenv('DB_HOST', 'postgres')} port={os.getenv('DB_PORT', '5432')} "
            f"dbname={os.getenv('DB_NAME', 'kubechron')} user={os.getenv('DB_USER', 'kubechron')} "
            f"password={os.getenv('DB_PASSWORD', '')} connect_timeout=3")


@contextmanager
def conn():
    c = psycopg.connect(dsn(), row_factory=dict_row, autocommit=True)
    try:
        yield c
    finally:
        c.close()


def query(sql, params=None):
    with conn() as c:
        return c.execute(sql, params).fetchall()


def one(sql, params=None):
    with conn() as c:
        return c.execute(sql, params).fetchone()


def ping() -> bool:
    try:
        one("SELECT 1 AS ok")
        return True
    except Exception:  # noqa: BLE001
        return False


def audit(action: str, target: str, detail: dict | None = None) -> None:
    try:
        with conn() as c:
            c.execute("INSERT INTO audit_log (action, target, detail) VALUES (%s, %s, %s::jsonb)",
                      (action, target, json.dumps(detail or {}, default=str)))
    except Exception:  # noqa: BLE001 - auditing must never break the request
        pass
