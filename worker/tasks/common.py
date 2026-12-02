"""Shared helpers for every KubeChron task: config, logging, database, paths."""
import datetime as dt
import json
import os
import socket
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
LOGS_DIR = DATA_DIR / "logs"
INBOX_DIR = DATA_DIR / "inbox"
RESULTS_DIR = DATA_DIR / "results"


class TaskFatal(Exception):
    """A failure that must NOT be retried (worker exits with code 42,
    which the Job's podFailurePolicy maps to FailJob)."""


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def ensure_dirs() -> None:
    for d in (REPORTS_DIR, BACKUPS_DIR, LOGS_DIR, INBOX_DIR, INBOX_DIR / "processed",
              INBOX_DIR / "rejected", RESULTS_DIR):
        d.mkdir(parents=True, exist_ok=True)


class Context:
    """Information about the current execution, mostly from the Downward API."""

    def __init__(self, task: str):
        self.task = task
        self.job_name = os.getenv("JOB_NAME") or f"local-{task}"
        self.pod_name = os.getenv("POD_NAME") or socket.gethostname()
        self.cronjob = os.getenv("CRONJOB_NAME") or None
        self.trigger = os.getenv("TRIGGER", "scheduled")
        self.namespace = os.getenv("POD_NAMESPACE", "kubechron")
        self.index = os.getenv("JOB_COMPLETION_INDEX")  # set for Indexed Jobs
        self.started = now()
        self._logfile = None

    def env(self, key: str, default: str = "") -> str:
        return os.getenv(key, default)

    def env_int(self, key: str, default: int) -> int:
        try:
            return int(os.getenv(key, default))
        except ValueError:
            return default

    def env_float(self, key: str, default: float) -> float:
        try:
            return float(os.getenv(key, default))
        except ValueError:
            return default

    def log(self, msg: str, level: str = "INFO", **fields) -> None:
        """Structured log line to stdout (kubectl logs) and to /data/logs/<task>.log."""
        line = {"ts": now().isoformat(timespec="seconds"), "level": level,
                "task": self.task, "job": self.job_name, "msg": msg}
        if self.index is not None:
            line["index"] = self.index
        line.update(fields)
        text = json.dumps(line, default=str)
        print(text, flush=True)
        try:
            if self._logfile is None:
                LOGS_DIR.mkdir(parents=True, exist_ok=True)
                self._logfile = open(LOGS_DIR / f"{self.task}.log", "a", encoding="utf-8")
            self._logfile.write(text + "\n")
            self._logfile.flush()
        except OSError:
            pass


def db_dsn() -> str:
    return (f"host={os.getenv('DB_HOST', 'postgres')} port={os.getenv('DB_PORT', '5432')} "
            f"dbname={os.getenv('DB_NAME', 'kubechron')} user={os.getenv('DB_USER', 'kubechron')} "
            f"password={os.getenv('DB_PASSWORD', '')} connect_timeout=5")


@contextmanager
def db():
    conn = psycopg.connect(db_dsn(), row_factory=dict_row, autocommit=False)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def stamp() -> str:
    return now().strftime("%Y%m%d-%H%M%S")


def exit_code_for(exc: BaseException) -> int:
    return 42 if isinstance(exc, TaskFatal) else 1


def eprint(*a):
    print(*a, file=sys.stderr, flush=True)
