"""
Google AI Studio (Gemini) connector.

Uses Gemini's OpenAI-compatible Chat Completions endpoint, so the request and
response shape (and the shared retry helper) are identical to the OpenAI/Groq
providers — only the URL, key and model names differ.
"""

import requests

from config.settings import GEMINI_API_KEY, GEMINI_MODEL_FAST, GEMINI_MODEL_TEXT, GEMINI_REASONING_EFFORT
from core.llm.base import LLMProvider, LLMQuotaExceededError, build_session, is_quota_error, post_with_retry


class GeminiProvider(LLMProvider):
    name = "gemini"

    API_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"

    def __init__(self):
        self._session = build_session()
        self._headers = {
            "Authorization": f"Bearer {GEMINI_API_KEY}",
            "Content-Type": "application/json",
        }

    def complete(self, messages: list, *, kind: str = "text", temperature: float, max_tokens: int) -> str:
        model = GEMINI_MODEL_FAST if kind == "fast" else GEMINI_MODEL_TEXT

        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if GEMINI_REASONING_EFFORT:
            payload["reasoning_effort"] = GEMINI_REASONING_EFFORT

        try:
            response = post_with_retry(self._session, self.API_URL, self._headers, payload)
        except requests.exceptions.HTTPError as e:
            if is_quota_error(e.response):
                raise LLMQuotaExceededError(f"{self.name}: {e}") from e
            raise

        content = response.json()["choices"][0]["message"].get("content") or ""
        return content.strip()
