"""
Translated title to English using Google and MyMemory translators, with error handling and normalization.

Using by fetch_news during execution of the ingestion pipeline.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from functools import lru_cache

from deep_translator import GoogleTranslator, MyMemoryTranslator

logger = logging.getLogger("prefa_news.ingestion")

MAX_TITLE_LENGTH = 500
_ERROR_MARKERS = ("error 500", "server error", "please try again later", "<html")
_RATE_LIMIT_MARKERS = ("too many requests", "rate limit", "rate-limit", "429")
_REQUEST_INTERVAL_SECONDS = 0.25
_MAX_RATE_LIMIT_RETRIES = 2
_request_lock = threading.Lock()
_last_request_at: float | None = None


@lru_cache(maxsize=1)
def _google_translator() -> GoogleTranslator:
    return GoogleTranslator(source="pt", target="en")


@lru_cache(maxsize=1)
def _mymemory_translator() -> MyMemoryTranslator:
    return MyMemoryTranslator(source="portuguese brazil", target="english")


def _looks_like_error(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _ERROR_MARKERS)


def _normalize_translation(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _request_translation(translator: GoogleTranslator | MyMemoryTranslator, title: str) -> str | None:
    global _last_request_at

    with _request_lock:
        now = time.monotonic()
        if _last_request_at is not None:
            wait = _REQUEST_INTERVAL_SECONDS - (now - _last_request_at)
            if wait > 0:
                time.sleep(wait)
        _last_request_at = time.monotonic()
        return translator.translate(title)


def _translate_with_google(title: str) -> str | None:
    translated = _request_translation(_google_translator(), title)
    if not translated:
        return None
    result = _normalize_translation(translated)
    if _looks_like_error(result):
        return None
    return result


def _translate_with_mymemory(title: str) -> str | None:
    translated = _request_translation(_mymemory_translator(), title)
    if not translated:
        return None
    result = _normalize_translation(translated)
    if _looks_like_error(result):
        return None
    return result


def _is_rate_limit_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(marker in message for marker in _RATE_LIMIT_MARKERS)


def translate_title_to_english(title: str) -> str:
    """Translate a title to English; if it fails, return the original text."""
    title = (title or "").strip()
    if not title:
        return title

    providers = (
        ("Google", _translate_with_google),
        ("MyMemory", _translate_with_mymemory),
    )
    for provider, translate in providers:
        for retry in range(_MAX_RATE_LIMIT_RETRIES + 1):
            try:
                translated = translate(title)
                if translated:
                    return translated[:MAX_TITLE_LENGTH]
                break
            except Exception as exc:
                if _is_rate_limit_error(exc) and retry < _MAX_RATE_LIMIT_RETRIES:
                    delay = 2**retry
                    logger.warning(
                        "%s limit exceeded; retrying in %s s [%s]: %s",
                        provider,
                        delay,
                        title[:80],
                        exc,
                    )
                    time.sleep(delay)
                    continue
                logger.warning("Failed to translate title with %s [%s]: %s", provider, title[:80], exc)
                break

    logger.warning("Failed to translate title; Returning FALSE")
    return False
