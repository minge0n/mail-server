"""Internationalization middleware — locale detection and injection.

Determines the request locale from:
1. Accept-Language header (highest priority).
2. Authenticated user's preferred_language.
3. Fallback: "en".

Sets ``request.state.locale`` for use by error message formatting.
"""

import contextlib
import json
import logging
import re
from pathlib import Path
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint

logger = logging.getLogger(__name__)

SUPPORTED_LOCALES = frozenset({"en", "ko"})
DEFAULT_LOCALE = "en"

# Message catalog cache: locale -> dict of message keys
_messages: dict[str, dict[str, str]] = {}


def _load_messages() -> None:
    """Load message catalogs from disk (lazy, once per process)."""
    if _messages:
        return

    messages_dir = Path(__file__).resolve().parent.parent / "i18n" / "messages"
    for locale in SUPPORTED_LOCALES:
        path = messages_dir / f"{locale}.json"
        if path.exists():
            with open(path, encoding="utf-8") as f:
                _messages[locale] = json.load(f)
        else:
            logger.warning("Missing message catalog: %s", path)
            _messages[locale] = {}


def get_message(key: str, locale: str = DEFAULT_LOCALE, **kwargs: Any) -> str:
    """Look up a localized message by key.

    Args:
        key: Message key (e.g., "USER_NOT_FOUND").
        locale: Locale code ("en" or "ko").
        **kwargs: Format arguments to interpolate into the message.

    Returns:
        Localized message string, or the key itself as fallback.
    """
    _load_messages()
    catalog = _messages.get(locale, _messages.get(DEFAULT_LOCALE, {}))
    template = catalog.get(key, key)
    try:
        return template.format(**kwargs) if kwargs else template
    except (KeyError, IndexError):
        return template


def parse_accept_language(header: str) -> str | None:
    """Parse the Accept-Language header and return the best supported locale.

    Supports the quality-value syntax: ``en-US,en;q=0.9,ko;q=0.8``

    Returns:
        Best matching locale from SUPPORTED_LOCALES, or None if no match.
    """
    if not header:
        return None

    # Parse language tags with optional quality values
    # Example: en-US,en;q=0.9,ko;q=0.8
    languages: list[tuple[str, float]] = []
    for part in header.split(","):
        part = part.strip()
        if not part:
            continue

        # Split by semicolon to get language and quality
        segments = part.split(";")
        lang = segments[0].strip().lower()
        quality = 1.0

        for seg in segments[1:]:
            seg = seg.strip()
            match = re.match(r"q\s*=\s*([0-9.]+)", seg)
            if match:
                with contextlib.suppress(ValueError):
                    quality = float(match.group(1))

        languages.append((lang, quality))

    # Sort by quality descending
    languages.sort(key=lambda x: x[1], reverse=True)

    for lang, _ in languages:
        # Exact match
        if lang in SUPPORTED_LOCALES:
            return lang
        # Base language match (e.g., "en-US" -> "en")
        base = lang.split("-")[0]
        if base in SUPPORTED_LOCALES:
            return base

    return None


class I18nMiddleware(BaseHTTPMiddleware):
    """FastAPI middleware that resolves the request locale.

    Sets ``request.state.locale`` to the determined locale string.

    Resolution order:
    1. Accept-Language header.
    2. Authenticated user's preferred_language (from JWT payload if available).
    3. Default locale ("en").
    """

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        """Set request.state.locale before passing to route handlers."""
        locale = DEFAULT_LOCALE

        # 1. Try Accept-Language header
        accept_lang = request.headers.get("Accept-Language")
        if accept_lang:
            parsed = parse_accept_language(accept_lang)
            if parsed:
                locale = parsed

        # 2. Fallback to user preferred_language from JWT (if already decoded)
        # The JWT is decoded in deps.py; at middleware level we check if it
        # was already set by a prior middleware or dependency.
        if locale == DEFAULT_LOCALE:
            # We can attempt to read the user payload if available
            user_payload = getattr(request.state, "user", None)
            if isinstance(user_payload, dict):
                pref = user_payload.get("preferred_language")
                if pref and pref in SUPPORTED_LOCALES:
                    locale = pref

        request.state.locale = locale

        response = await call_next(request)

        # Set Content-Language header to indicate the response language
        response.headers["Content-Language"] = locale

        return response
