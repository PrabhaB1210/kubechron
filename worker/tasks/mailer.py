"""SMTP helper used by the shortage-notifier and the smtp-test task.

Configuration comes from environment variables (ConfigMap `kubechron-smtp`
for the settings and Secret `kubechron-smtp` for the password):

  SMTP_HOST, SMTP_PORT      server address (MailHog test inbox or e.g. smtp.gmail.com:587)
  SMTP_TLS                  starttls | ssl | none
  SMTP_USER, SMTP_PASSWORD  login (leave empty for servers without authentication)
  SMTP_FROM                 sender address
  SMTP_TIMEOUT              seconds

Failure handling follows the project's exit-code contract:
  * cannot connect / timeout / server hang-up  -> ConnectionError  (exit 1, Kubernetes retries)
  * wrong password, no TLS/AUTH support, host or credentials not configured
                                               -> TaskFatal        (exit 42, no retry)
"""
import os
import smtplib
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .common import TaskFatal

PLACEHOLDER_DOMAINS = ("example.com", "example.org", "example.net", "example.edu")


@dataclass
class SmtpConfig:
    host: str
    port: int
    tls: str
    user: str
    password: str
    sender: str
    timeout: float

    @property
    def uses_auth(self) -> bool:
        return bool(self.user)


def load_config() -> SmtpConfig:
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        raise TaskFatal("SMTP_HOST is not configured - retrying will not help")
    tls = os.getenv("SMTP_TLS", "none").strip().lower()
    if tls not in ("starttls", "ssl", "none"):
        raise TaskFatal(f"SMTP_TLS must be starttls, ssl or none (got '{tls}')")
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    if user and not password:
        raise TaskFatal("SMTP_USER is set but SMTP_PASSWORD is empty - retrying will not help")
    try:
        port = int(os.getenv("SMTP_PORT", "25"))
        timeout = float(os.getenv("SMTP_TIMEOUT", "15"))
    except ValueError as e:
        raise TaskFatal(f"invalid SMTP number: {e}") from e
    sender = os.getenv("SMTP_FROM", "").strip() or user or "attendance@kubechron.local"
    return SmtpConfig(host, port, tls, user, password, sender, timeout)


def is_placeholder(address: str) -> bool:
    """True for reserved/demo addresses that must never be sent to a real SMTP server."""
    domain = address.rsplit("@", 1)[-1].lower()
    return any(domain == d or domain.endswith("." + d) for d in PLACEHOLDER_DOMAINS)


@contextmanager
def connect(cfg: SmtpConfig):
    """Open an authenticated SMTP session, translating errors into the exit-code contract."""
    smtp = None
    try:
        try:
            if cfg.tls == "ssl":
                smtp = smtplib.SMTP_SSL(cfg.host, cfg.port, timeout=cfg.timeout, context=ssl.create_default_context())
            else:
                smtp = smtplib.SMTP(cfg.host, cfg.port, timeout=cfg.timeout)
            smtp.ehlo()
            if cfg.tls == "starttls":
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if cfg.uses_auth:
                smtp.login(cfg.user, cfg.password)
        except smtplib.SMTPAuthenticationError as e:
            raise TaskFatal(f"SMTP login rejected ({e.smtp_code}): check SMTP_USER / SMTP_PASSWORD") from e
        except smtplib.SMTPNotSupportedError as e:
            raise TaskFatal(f"SMTP server does not support the requested feature: {e}") from e
        except ssl.SSLError as e:
            raise TaskFatal(f"TLS handshake failed - check SMTP_TLS and SMTP_PORT: {e}") from e
        except (smtplib.SMTPException, OSError) as e:   # refused, timeout, DNS, hang-up ...
            raise ConnectionError(f"cannot reach SMTP server {cfg.host}:{cfg.port}: {e}") from e
        yield smtp
    finally:
        if smtp is not None:
            try:
                smtp.quit()
            except Exception:  # noqa: BLE001 - closing must never hide the real error
                pass


def build_message(cfg: SmtpConfig, to: str, subject: str, text: str, html: str | None = None) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = cfg.sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="kubechron.local")
    msg["X-Mailer"] = "KubeChron"
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg
