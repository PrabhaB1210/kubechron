"""smtp-test: sends one test e-mail so you can verify the SMTP settings from the dashboard.

Wrong password -> exit 42 (no retry); server unreachable -> exit 1 (Kubernetes retries)."""
from . import mailer


def run(ctx):
    cfg = mailer.load_config()
    to = ctx.env("TO", "").strip() or ctx.env("NOTIFY_OVERRIDE_TO", "").strip()
    if "@" not in to:
        from .common import TaskFatal
        raise TaskFatal("no recipient: set the TO parameter or NOTIFY_OVERRIDE_TO")
    ctx.log("connecting to SMTP server", host=cfg.host, port=cfg.port, tls=cfg.tls, auth=cfg.uses_auth)
    with mailer.connect(cfg) as smtp:
        smtp.send_message(mailer.build_message(
            cfg, to, "KubeChron SMTP test",
            f"This is a test message from KubeChron.\nJob: {ctx.job_name}  Pod: {ctx.pod_name}\n",
            f"<p>This is a <b>test message</b> from KubeChron.</p><p>Job <code>{ctx.job_name}</code> &middot; "
            f"pod <code>{ctx.pod_name}</code></p>"))
    ctx.log("test mail sent", to=to)
    return {"to": to, "smtp_host": cfg.host, "port": cfg.port, "tls": cfg.tls}
