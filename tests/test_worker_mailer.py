import smtplib

import pytest

from tasks import mailer
from tasks.common import TaskFatal


def _env(monkeypatch, **kw):
    for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_TLS", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "SMTP_TIMEOUT"):
        monkeypatch.delenv(k, raising=False)
    for k, v in kw.items():
        monkeypatch.setenv(k, v)


def test_missing_host_is_fatal(monkeypatch):
    _env(monkeypatch)
    with pytest.raises(TaskFatal):
        mailer.load_config()


def test_user_without_password_is_fatal(monkeypatch):
    _env(monkeypatch, SMTP_HOST="smtp.example.test", SMTP_USER="me")
    with pytest.raises(TaskFatal):
        mailer.load_config()


def test_bad_tls_mode_is_fatal(monkeypatch):
    _env(monkeypatch, SMTP_HOST="h", SMTP_TLS="tls13")
    with pytest.raises(TaskFatal):
        mailer.load_config()


def test_config_defaults(monkeypatch):
    _env(monkeypatch, SMTP_HOST="mailhog", SMTP_PORT="1025")
    cfg = mailer.load_config()
    assert (cfg.host, cfg.port, cfg.tls, cfg.uses_auth) == ("mailhog", 1025, "none", False)
    assert cfg.sender


def test_connection_refused_is_retriable(monkeypatch):
    _env(monkeypatch, SMTP_HOST="127.0.0.1", SMTP_PORT="1", SMTP_TIMEOUT="1")
    with pytest.raises(ConnectionError):
        with mailer.connect(mailer.load_config()):
            pass


def test_auth_failure_is_fatal(monkeypatch):
    class Fake:
        def __init__(self, *a, **k): pass
        def ehlo(self): pass
        def login(self, u, p): raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        def quit(self): pass
    monkeypatch.setattr(mailer.smtplib, "SMTP", Fake)
    _env(monkeypatch, SMTP_HOST="h", SMTP_USER="u", SMTP_PASSWORD="p")
    with pytest.raises(TaskFatal):
        with mailer.connect(mailer.load_config()):
            pass


@pytest.mark.parametrize("addr,expected", [
    ("1rv23cs001@students.example.edu", True), ("a@example.com", True), ("a@mail.example.org", True),
    ("student@rvce.edu.in", False), ("me@gmail.com", False)])
def test_placeholder_addresses(addr, expected):
    assert mailer.is_placeholder(addr) is expected


def test_message_has_text_and_html_parts():
    cfg = mailer.SmtpConfig("h", 25, "none", "", "", "from@x.test", 5)
    msg = mailer.build_message(cfg, "to@x.test", "Subject", "plain", "<b>html</b>")
    assert msg["To"] == "to@x.test" and msg["Subject"] == "Subject"
    assert {p.get_content_type() for p in msg.iter_parts()} == {"text/plain", "text/html"}
