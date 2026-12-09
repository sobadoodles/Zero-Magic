"""A09: security events are structured, greppable, and never carry secrets."""
import json
import logging

from fastapi.testclient import TestClient

from app.main import app
from app.observability import JsonFormatter, configure_logging, security_event

PASSWORD = "test-passphrase-12345"


def record(message="event", **fields):
    rec = logging.LogRecord("zero_magic.security", logging.WARNING, __file__, 0,
                            message, (), None)
    for key, value in fields.items():
        setattr(rec, key, value)
    return rec


def test_formatter_emits_one_json_object_with_whitelisted_fields_only():
    rec = record(event="auth.login_failed", username="bob", ip="127.0.0.1",
                 password="never-log-this", token="also-never")
    payload = json.loads(JsonFormatter().format(rec))
    assert payload["event"] == "auth.login_failed"
    assert payload["logger"] == "zero_magic.security"
    assert payload["username"] == "bob" and payload["ip"] == "127.0.0.1"
    # Non-whitelisted extras cannot smuggle secrets into the line.
    assert "password" not in payload and "token" not in payload
    assert "never-log-this" not in json.dumps(payload)


def test_configure_logging_is_idempotent():
    configure_logging()
    configure_logging()
    handlers = [h for h in logging.getLogger("zero_magic").handlers
                if isinstance(h.formatter, JsonFormatter)]
    assert len(handlers) == 1


def test_security_event_keeps_its_stable_name(caplog):
    with caplog.at_level(logging.WARNING, logger="zero_magic.security"):
        security_event("auth.token_revoked", "API token revoked", user_id=7, token_id=3)
    entry = next(r for r in caplog.records if getattr(r, "event", None) == "auth.token_revoked")
    assert entry.user_id == 7 and entry.token_id == 3


def test_failed_login_writes_a_security_event(caplog):
    c = TestClient(app)
    c.post("/api/v1/auth/setup",
           json={"username": "owner", "password": PASSWORD, "name": "Saba"})
    with caplog.at_level(logging.WARNING, logger="zero_magic.security"):
        assert c.post("/api/v1/auth/login",
                      json={"username": "owner", "password": "wrong-password-1"}).status_code == 401
    events = [r for r in caplog.records if getattr(r, "event", None) == "auth.login_failed"]
    assert events and events[0].username == "owner"
    assert not hasattr(events[0], "password")
