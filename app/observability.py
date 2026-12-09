"""Structured JSON logging for application and security events (OWASP A09).

One line per event on the ``zero_magic`` logger namespace. A security event
carries a stable ``event`` name (``auth.login_failed``, ``auth.login_rate_limited``,
``card.stage_refused``, ``auth.token_revoked``) plus non-secret context, so it can
be grepped or forwarded to a collector without parsing prose.

Only a whitelist of fields is copied out of the record: extras from third-party
loggers can never smuggle a password or token into the log line.
"""
import json
import logging
import os
import sys
from datetime import datetime, timezone

_CONFIGURED = False
_FIELDS = ("event", "user_id", "username", "card_id", "board_id", "stage",
           "status", "reason", "ip", "path", "method", "token_id")

app_log = logging.getLogger("zero_magic.app")
security_log = logging.getLogger("zero_magic.security")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _FIELDS:
            value = getattr(record, field, None)
            if value is not None:
                payload[field] = value
        if "event" not in payload:
            payload["event"] = record.name
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(stream=None) -> None:
    """Install the JSON handler once for the whole ``zero_magic`` namespace."""
    global _CONFIGURED
    if _CONFIGURED:
        return
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("zero_magic")
    logger.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())
    if not any(isinstance(existing.formatter, JsonFormatter) for existing in logger.handlers):
        logger.addHandler(handler)
    _CONFIGURED = True


def security_event(event: str, message: str, **fields) -> None:
    """Record a security-relevant event at WARNING with a stable event name."""
    security_log.warning(message, extra={"event": event, **fields})


def app_event(event: str, message: str, **fields) -> None:
    app_log.info(message, extra={"event": event, **fields})
