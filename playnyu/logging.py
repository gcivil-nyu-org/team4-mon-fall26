import json
import logging
import re
from datetime import datetime, timezone

_EMAIL = re.compile(
    r"(?<![\w.+-])[\w.+-]+@(?:[\w-]+\.)+[A-Z]{2,}(?![\w.-])", re.IGNORECASE
)
_AUTHORIZATION = re.compile(
    r"(?i)(?P<prefix>[\"']?\bauthorization[\"']?\s*[:=]\s*[\"']?)"
    r"(?:bearer\s+)?(?P<value>[^\"'\s,;&}]+)(?P<suffix>[\"']?)"
)
_SECRET_ASSIGNMENT = re.compile(
    r"(?i)(?P<prefix>[\"']?\b(password|passwd|pwd|token|access_token|"
    r"refresh_token|secret|api[_-]?key)\b[\"']?\s*[=:]\s*[\"']?)"
    r"(?P<value>[^\"'\s,;&}\]]+)(?P<suffix>[\"']?)"
)
_BEARER_TOKEN = re.compile(r"(?i)\b(Bearer\s+)[A-Za-z0-9._~+/-]+=*")
_VERIFICATION_PATH = re.compile(r"(?i)(/verify/)[^/\s?]+/[^/\s?]+")


def _redact(message):
    message = _EMAIL.sub("[redacted-email]", message)
    message = _AUTHORIZATION.sub(r"\g<prefix>[redacted]\g<suffix>", message)
    message = _SECRET_ASSIGNMENT.sub(r"\g<prefix>[redacted]\g<suffix>", message)
    message = _BEARER_TOKEN.sub(r"\1[redacted]", message)
    return _VERIFICATION_PATH.sub(r"\1[redacted]", message)


class SensitiveJSONFormatter(logging.Formatter):
    """Write one redacted JSON object per log record."""

    def format(self, record):
        timestamp = datetime.fromtimestamp(record.created, timezone.utc)
        event = {
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace(
                "+00:00", "Z"
            ),
            "level": record.levelname,
            "logger": record.name,
            "message": _redact(record.getMessage()),
        }
        if record.exc_info:
            event["exception"] = _redact(self.formatException(record.exc_info))
        if record.stack_info:
            event["stack"] = _redact(self.formatStack(record.stack_info))
        return json.dumps(event, ensure_ascii=False, separators=(",", ":"))
