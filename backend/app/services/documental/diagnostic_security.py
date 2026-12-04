"""Export-only redaction. Never change the editor, identities or provider URLs."""

import re
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode

PRIVATE = frozenset(
    {
        "authorization",
        "password",
        "secret",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "token",
        "signature",
        "sig",
        "auth",
        "key",
        "x-amz-signature",
        "x-amz-credential",
        "x-amz-security-token",
    }
)


def redact(value):
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if str(k).casefold() in PRIVATE else redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact(v) for v in value]
    if not isinstance(value, str):
        return value

    def url(match):
        raw = match.group()
        try:
            parts = urlsplit(raw)
            if parts.username or parts.password:
                return "[PRIVATE_URL_REDACTED]"
            query = [
                (k, "[REDACTED]" if k.casefold() in PRIVATE else v)
                for k, v in parse_qsl(parts.query, keep_blank_values=True)
            ]
            fragment = parts.fragment
            if any(k.casefold() in PRIVATE for k, _ in parse_qsl(fragment)):
                fragment = "[REDACTED]"
            return (
                urlunsplit(
                    (parts.scheme, parts.netloc, parts.path, urlencode(query), fragment)
                )
                if query != parse_qsl(parts.query, keep_blank_values=True)
                or fragment != parts.fragment
                else raw
            )
        except ValueError:
            return "[INVALID_URL_REDACTED]"

    return re.sub(r'https?://[^\s<>"\']+', url, value)
