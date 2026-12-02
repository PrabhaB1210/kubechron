"""health-check: probes HTTP and TCP endpoints and stores the results (uptime history)."""
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

from .common import db

DEFAULT_TARGETS = ("backend=http://kubechron-backend:8000/api/health,"
                   "frontend=http://kubechron-frontend:8080/healthz,"
                   "postgres=tcp://postgres:5432")


def _probe(url, timeout):
    t0 = time.monotonic()
    parsed = urlparse(url)
    try:
        if parsed.scheme == "tcp":
            with socket.create_connection((parsed.hostname, parsed.port or 80), timeout=timeout):
                pass
            return True, None, int((time.monotonic() - t0) * 1000), "tcp connect ok"
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            code = resp.status
        return 200 <= code < 400, code, int((time.monotonic() - t0) * 1000), "ok"
    except urllib.error.HTTPError as exc:
        return False, exc.code, int((time.monotonic() - t0) * 1000), str(exc.reason)
    except Exception as exc:  # DNS failure, timeout, refused...
        return False, None, int((time.monotonic() - t0) * 1000), f"{type(exc).__name__}: {exc}"


def run(ctx):
    timeout = ctx.env_float("TIMEOUT_SECONDS", 3)
    raw = ctx.env("HEALTH_TARGETS", DEFAULT_TARGETS)
    targets = [t.split("=", 1) for t in raw.split(",") if "=" in t]
    results = []
    for name, url in targets:
        ok, code, ms, detail = _probe(url.strip(), timeout)
        results.append({"target": name.strip(), "url": url.strip(), "ok": ok,
                        "status_code": code, "latency_ms": ms, "detail": detail[:200]})
        ctx.log("probe", target=name, ok=ok, latency_ms=ms, status_code=code)

    with db() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO health_checks (target, url, ok, status_code, latency_ms, detail)
                   VALUES (%(target)s, %(url)s, %(ok)s, %(status_code)s, %(latency_ms)s, %(detail)s)""",
                results)

    down = [r["target"] for r in results if not r["ok"]]
    return {"checked": len(results), "healthy": len(results) - len(down), "down": down,
            "latency_ms": {r["target"]: r["latency_ms"] for r in results}}
