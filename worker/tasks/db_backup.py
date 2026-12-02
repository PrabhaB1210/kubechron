"""db-backup: pg_dump | gzip into the backups volume, verify it, keep the newest N."""
import gzip
import hashlib
import json
import os
import subprocess

from .common import BACKUPS_DIR, TaskFatal, human_bytes, stamp


def run(ctx):
    retention = max(1, ctx.env_int("RETENTION", 5))
    target = BACKUPS_DIR / f"kubechron-{stamp()}.sql.gz"
    tmp = target.with_suffix(".gz.part")

    env = dict(os.environ, PGPASSWORD=os.getenv("DB_PASSWORD", ""))
    cmd = ["pg_dump", "-h", os.getenv("DB_HOST", "postgres"), "-p", os.getenv("DB_PORT", "5432"),
           "-U", os.getenv("DB_USER", "kubechron"), "--no-owner", "--clean", "--if-exists",
           os.getenv("DB_NAME", "kubechron")]
    ctx.log("starting pg_dump", target=target.name)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    except FileNotFoundError as exc:
        raise TaskFatal("pg_dump is not installed in the image") from exc

    sha = hashlib.sha256()
    with gzip.open(tmp, "wb", compresslevel=6) as gz:
        for chunk in iter(lambda: proc.stdout.read(65536), b""):
            gz.write(chunk)
    err = proc.stderr.read().decode(errors="replace")
    if proc.wait() != 0:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"pg_dump failed: {err.strip()[:300]}")  # retriable (DB may be restarting)

    # Verify: the archive must decompress cleanly and contain table definitions
    tables = 0
    with gzip.open(tmp, "rb") as gz:
        for line in gz:
            sha.update(line)
            if line.startswith(b"CREATE TABLE"):
                tables += 1
    if tables == 0:
        tmp.unlink(missing_ok=True)
        raise TaskFatal("backup verification failed: no tables found in dump")
    tmp.rename(target)

    size = target.stat().st_size
    meta = {"file": target.name, "bytes": size, "sha256": sha.hexdigest(), "tables": tables}
    target.with_suffix(".json").write_text(json.dumps(meta, indent=2))
    ctx.log("backup verified", **meta)

    # Retention: keep the newest N backups, delete the rest
    backups = sorted(BACKUPS_DIR.glob("kubechron-*.sql.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = []
    for old in backups[retention:]:
        old.unlink(missing_ok=True)
        old.with_suffix(".json").unlink(missing_ok=True)
        removed.append(old.name)
    if removed:
        ctx.log("retention applied", removed=removed, kept=retention)

    return {"size": human_bytes(size), "bytes": size, "tables": tables, "sha256": sha.hexdigest()[:16],
            "kept": min(len(backups), retention), "removed": len(removed),
            "artifact": f"backups/{target.name}"}
