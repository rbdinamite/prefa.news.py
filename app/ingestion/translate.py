"""Translate Portuguese news titles to English using the configured Groq model."""
from __future__ import annotations

import logging
import re

from openai import OpenAI

from app.config import get_settings

logger = logging.getLogger("prefa_news.ingestion")

MAX_TITLE_LENGTH = 500


def _normalize_translation(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def translate_title_to_english(title: str) -> str | bool:
    """Translate a title to English; return False when translation is unavailable."""
    title = (title or "").strip()
    if not title:
        return title

    settings = get_settings()
    if not settings.GROQ_ENABLED or not settings.GROQ_API_KEY or not settings.GROQ_MODEL:
        logger.error("Title translation requires GROQ_ENABLED, GROQ_API_KEY, and GROQ_MODEL")
        return False

    client_kwargs = {"api_key": settings.GROQ_API_KEY}
    if settings.GROQ_API_BASE_URL:
        client_kwargs["base_url"] = settings.GROQ_API_BASE_URL

    try:
        client = OpenAI(**client_kwargs)
        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Translate Brazilian Portuguese news titles into natural English. "
                        "Preserve the original meaning, names, dates, numbers, and official "
                        "document identifiers. Return only the translated title."
                    ),
                },
                {"role": "user", "content": title[:MAX_TITLE_LENGTH]},
            ],
            temperature=0,
        )
        translated = response.choices[0].message.content
        if not translated:
            raise ValueError("Groq returned an empty translation.")
        result = _normalize_translation(translated)
        if not result:
            raise ValueError("Groq returned an empty translation.")
        return result[:MAX_TITLE_LENGTH]
    except Exception as exc:
        logger.warning("Failed to translate title with Groq [%s]: %s", title[:80], exc)
        return False
