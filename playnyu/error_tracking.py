"""Sentry setup and privacy filtering for error events."""

import copy
import re
from urllib.parse import urlsplit, urlunsplit

_SENSITIVE_KEY = re.compile(
    r"(?:password|passwd|secret|token|api[_-]?key|authorization|cookie|"
    r"csrf|session|email|user(?:name)?|ip(?:_address)?|phone)",
    re.IGNORECASE,
)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
_CREDENTIAL = re.compile(
    r"\b(password|passwd|secret|token|api[_-]?key)\s*[:=]\s*[^\s,;]+",
    re.IGNORECASE,
)
_BEARER = re.compile(r"\bBearer\s+[^\s,;]+", re.IGNORECASE)
_VERIFY_PATH = re.compile(r"(/verify/)[^/]+/[^/]+", re.IGNORECASE)


def _redact_text(value):
    """Remove common credentials, email addresses, and verification tokens."""
    value = _CREDENTIAL.sub(r"\1=[Filtered]", value)
    value = _BEARER.sub("Bearer [Filtered]", value)
    value = _EMAIL.sub("[Filtered email]", value)
    return _VERIFY_PATH.sub(r"\1[Filtered]/[Filtered]", value)


def _scrub(value):
    """Recursively scrub sensitive fields and identifying strings."""
    if isinstance(value, dict):
        result = {}
        for key, nested in value.items():
            if _SENSITIVE_KEY.search(str(key)):
                result[key] = "[Filtered]"
            else:
                result[key] = _scrub(nested)
        return result
    if isinstance(value, list):
        return [_scrub(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_scrub(item) for item in value)
    if isinstance(value, str):
        return _redact_text(value)
    return value


def _scrub_request(event):
    request = event.get("request")
    if not isinstance(request, dict):
        return

    # Do not send headers, cookies, request bodies, query strings, or WSGI
    # environment values. These can contain credentials and personal data.
    for key in ("headers", "cookies", "data", "env", "query_string"):
        request.pop(key, None)

    url = request.get("url")
    if isinstance(url, str):
        parsed = urlsplit(url)
        path = _VERIFY_PATH.sub(r"\1[Filtered]/[Filtered]", parsed.path)
        host = parsed.netloc.rsplit("@", 1)[-1]
        request["url"] = urlunsplit((parsed.scheme, host, path, "", ""))


def scrub_sentry_event(event, hint):
    """Return a sanitized event before it is sent to Sentry."""
    sanitized = _scrub(copy.deepcopy(event))
    sanitized.pop("user", None)
    _scrub_request(sanitized)

    # Breadcrumb payloads often contain request or application data. Keep the
    # event trail's messages while dropping those payloads.
    breadcrumbs = sanitized.get("breadcrumbs")
    if isinstance(breadcrumbs, dict) and isinstance(breadcrumbs.get("values"), list):
        for breadcrumb in breadcrumbs["values"]:
            if isinstance(breadcrumb, dict):
                breadcrumb.pop("data", None)
    return sanitized


def scrub_sentry_breadcrumb(breadcrumb, hint):
    """Drop breadcrumb payloads and sanitize their messages before recording."""
    sanitized = _scrub(copy.deepcopy(breadcrumb))
    sanitized.pop("data", None)
    return sanitized


def initialize_sentry(dsn, environment):
    """Initialize Django error reporting when an environment DSN is present."""
    if not dsn:
        return False

    import sentry_sdk
    from sentry_sdk.integrations.django import DjangoIntegration

    sentry_sdk.init(
        dsn=dsn,
        environment=environment,
        send_default_pii=False,
        integrations=[DjangoIntegration()],
        before_send=scrub_sentry_event,
        before_breadcrumb=scrub_sentry_breadcrumb,
    )
    return True
