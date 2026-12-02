"""Mail inbox for the dashboard. In 'mailhog' mode every e-mail the shortage-notifier sends is captured by the
in-cluster MailHog test server and shown here; in 'external' mode mail goes to the real SMTP server and only the
delivery log (notifications table) is available."""
import json
import urllib.error
import urllib.request
from email.header import decode_header, make_header

from . import config


def _get(path, timeout=4):
    with urllib.request.urlopen(config.MAILHOG_URL.rstrip("/") + path, timeout=timeout) as r:
        return json.loads(r.read().decode())


def _h(value):
    try:
        return str(make_header(decode_header(value)))
    except Exception:  # noqa: BLE001
        return value


def _addr(a):
    return f"{a.get('Mailbox', '')}@{a.get('Domain', '')}"


def simplify(msg):
    h = msg.get("Content", {}).get("Headers", {})
    body = msg.get("Content", {}).get("Body", "")
    mime = msg.get("MIME") or {}
    parts = [p for p in (mime.get("Parts") or [])]
    html = text = None
    for p in parts:
        ctype = " ".join(p.get("Headers", {}).get("Content-Type", [])).lower()
        if "text/html" in ctype:
            html = p.get("Body")
        elif "text/plain" in ctype:
            text = p.get("Body")
    return {"id": msg.get("ID"), "created": msg.get("Created"),
            "from": _addr(msg.get("From", {})), "to": [_addr(t) for t in (msg.get("To") or [])],
            "subject": _h((h.get("Subject") or [""])[0]), "text": text or (body if not html else None), "html": html,
            "size": msg.get("Content", {}).get("Size")}


def status():
    return {"mode": config.SMTP_MODE, "host": config.SMTP_HOST, "port": config.SMTP_PORT, "sender": config.SMTP_FROM or None,
            "override_to": config.NOTIFY_OVERRIDE_TO or None, "inbox_available": bool(config.MAILHOG_URL)}


def messages(limit=30):
    if not config.MAILHOG_URL:
        return {"available": False, "total": 0, "messages": []}
    try:
        data = _get(f"/api/v2/messages?limit={int(limit)}")
        return {"available": True, "total": data.get("total", 0), "messages": [simplify(m) for m in data.get("items", [])]}
    except Exception as e:  # noqa: BLE001
        return {"available": False, "error": f"cannot reach the mail inbox: {e}", "total": 0, "messages": []}


def clear():
    req = urllib.request.Request(config.MAILHOG_URL.rstrip("/") + "/api/v1/messages", method="DELETE")
    urllib.request.urlopen(req, timeout=4).read()
