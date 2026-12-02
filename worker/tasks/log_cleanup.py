"""log-cleanup: delete expired logs, compress big ones, report reclaimed space."""
import gzip
import shutil
import time

from .common import LOGS_DIR, human_bytes


def run(ctx):
    max_age_min = ctx.env_int("MAX_AGE_MINUTES", 60)        # delete files older than this
    compress_kb = ctx.env_int("COMPRESS_OVER_KB", 64)       # gzip active logs bigger than this
    dry_run = ctx.env("DRY_RUN", "false").lower() == "true"
    cutoff = time.time() - max_age_min * 60

    deleted, compressed, freed, scanned = [], [], 0, 0
    for f in sorted(LOGS_DIR.rglob("*")):
        if not f.is_file():
            continue
        scanned += 1
        st = f.stat()
        if st.st_mtime < cutoff:
            freed += st.st_size
            deleted.append(f.name)
            if not dry_run:
                f.unlink(missing_ok=True)
        elif f.suffix == ".log" and st.st_size > compress_kb * 1024 and f.name != f"{ctx.task}.log":
            # rotate: compress the current content, then truncate the original
            gz_path = f.with_name(f"{f.stem}-{int(time.time())}.log.gz")
            if not dry_run:
                with open(f, "rb") as src, gzip.open(gz_path, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                saved = st.st_size - gz_path.stat().st_size
                f.write_bytes(b"")
                freed += max(saved, 0)
            compressed.append(f.name)

    remaining = sum(p.stat().st_size for p in LOGS_DIR.rglob("*") if p.is_file())
    ctx.log("cleanup done", scanned=scanned, deleted=len(deleted), compressed=len(compressed),
            freed=human_bytes(freed), dry_run=dry_run)
    return {"scanned": scanned, "deleted": len(deleted), "compressed": len(compressed),
            "freed": human_bytes(freed), "freed_bytes": freed, "remaining": human_bytes(remaining),
            "dry_run": dry_run, "deleted_files": deleted[:20]}
