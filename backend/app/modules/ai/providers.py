from abc import ABC, abstractmethod
from dataclasses import dataclass
import re
import time

import httpx

from app.core.config import settings
from app.core.logging import logger


class LLMProviderError(Exception):
    """Structured error raised when an LLM provider call fails."""

    def __init__(self, message: str, provider: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


@dataclass
class LLMResult:
    raw_text: str
    provider: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    estimated_cost_usd: float


# Approximate per-1M token pricing (USD) for cost estimation
MODEL_PRICING_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
}


def estimate_cost_usd(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_rate, out_rate = MODEL_PRICING_PER_1M.get(model, (0.20, 0.80))
    cost = (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000
    return round(cost, 6)


class LLMProvider(ABC):
    name: str
    model: str

    @abstractmethod
    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        """Generate structured JSON output from the LLM provider."""

    def _run_with_retries(self, fn) -> LLMResult:
        last_exc: Exception | None = None
        for attempt in range(settings.LLM_MAX_RETRIES + 1):
            try:
                return fn()
            except LLMProviderError as exc:
                last_exc = exc
                if not exc.retryable or attempt >= settings.LLM_MAX_RETRIES:
                    raise
                sleep_s = 0.5 * (2**attempt)
                logger.warning(
                    "Retrying %s provider (attempt %d/%d) after error: %s",
                    self.name,
                    attempt + 1,
                    settings.LLM_MAX_RETRIES,
                    str(exc),
                )
                time.sleep(sleep_s)
        raise LLMProviderError(str(last_exc or "Provider request failed"), self.name)


class OpenAIProvider(LLMProvider):
    name = "openai"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = (api_key if api_key is not None else settings.OPENAI_API_KEY).strip()
        self.model = model or settings.OPENAI_MODEL

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        if not self.api_key:
            raise LLMProviderError(
                "OpenAI API key is not configured on the server.",
                provider=self.name,
                retryable=False,
            )

        def _call() -> LLMResult:
            try:
                with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
                    res = client.post(
                        "https://api.openai.com/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {self.api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": self.model,
                            "response_format": {"type": "json_object"},
                            "temperature": 0.4,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
            except httpx.TimeoutException as exc:
                raise LLMProviderError(
                    "OpenAI request timed out.", provider=self.name, retryable=True
                ) from exc
            except httpx.HTTPError as exc:
                raise LLMProviderError(
                    "Network error communicating with OpenAI.", provider=self.name, retryable=True
                ) from exc

            if res.status_code in (429, 500, 502, 503, 504):
                raise LLMProviderError(
                    f"OpenAI temporary error (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=True,
                )
            if res.status_code >= 400:
                raise LLMProviderError(
                    f"OpenAI rejected request (HTTP {res.status_code}).",
                    provider=self.name,
                    retryable=False,
                )

            data = res.json()
            try:
                raw_text = data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMProviderError(
                    "Malformed response payload from OpenAI.", provider=self.name, retryable=False
                ) from exc

            usage = data.get("usage") or {}
            p_tok = int(usage.get("prompt_tokens", 0))
            c_tok = int(usage.get("completion_tokens", 0))
            t_tok = int(usage.get("total_tokens", p_tok + c_tok))
            return LLMResult(
                raw_text=raw_text,
                provider=self.name,
                model=self.model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                estimated_cost_usd=estimate_cost_usd(self.model, p_tok, c_tok),
            )

        return self._run_with_retries(_call)


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = (api_key if api_key is not None else settings.GEMINI_API_KEY).strip()
        self.model = model or settings.GEMINI_MODEL

    @staticmethod
    def _sanitize_error_text(text: str, api_key: str) -> str:
        sanitized = text
        if api_key:
            sanitized = sanitized.replace(api_key, "[REDACTED]")
        sanitized = re.sub(
            r"(?i)(key=|bearer\s+|x-goog-api-key[\"':\s=]+)[^\s&\"',}]+",
            r"\1[REDACTED]",
            sanitized,
        )
        sanitized = re.sub(r"\b(?:AIza[0-9A-Za-z_-]{10,}|AQ\.[0-9A-Za-z_.-]{10,})", "[REDACTED]", sanitized)
        return sanitized

    @classmethod
    def _extract_error_details(cls, res: httpx.Response, api_key: str) -> tuple[str | None, str | None, str]:
        raw_text = ""
        try:
            raw_text = res.text or ""
        except Exception:
            raw_text = ""

        err_status: str | None = None
        err_message: str | None = None
        try:
            payload = res.json()
            if isinstance(payload, dict):
                err = payload.get("error")
                if isinstance(err, dict):
                    raw_status = err.get("status")
                    raw_msg = err.get("message")
                    err_status = str(raw_status) if raw_status is not None else None
                    err_message = str(raw_msg) if raw_msg is not None else None
        except Exception:
            pass

        safe_status = cls._sanitize_error_text(err_status, api_key) if err_status else None
        safe_message = cls._sanitize_error_text(err_message, api_key) if err_message else None
        safe_body = cls._sanitize_error_text(raw_text, api_key)[:1000]
        return safe_status, safe_message, safe_body

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResult:
        if not self.api_key:
            raise LLMProviderError(
                "Gemini API key is not configured on the server.",
                provider=self.name,
                retryable=False,
            )

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent"
        )

        def _call() -> LLMResult:
            try:
                with httpx.Client(timeout=settings.LLM_TIMEOUT_SECONDS) as client:
                    res = client.post(
                        url,
                        headers={
                            "Content-Type": "application/json",
                            "x-goog-api-key": self.api_key,
                        },
                        json={
                            "systemInstruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": {
                                "temperature": 0.4,
                                "responseMimeType": "application/json",
                            },
                        },
                    )
            except httpx.TimeoutException as exc:
                raise LLMProviderError(
                    "Gemini request timed out.", provider=self.name, retryable=True
                ) from exc
            except httpx.HTTPError as exc:
                raise LLMProviderError(
                    "Network error communicating with Gemini.", provider=self.name, retryable=True
                ) from exc

            if res.status_code >= 400:
                err_status, err_message, safe_body = self._extract_error_details(res, self.api_key)
                logger.error(
                    "Gemini API error (HTTP %s, model=%s, status=%s, message=%s): body=%s",
                    res.status_code,
                    self.model,
                    err_status or "unknown",
                    err_message or "none",
                    safe_body or "<empty>",
                )
                detail_parts = [p for p in (err_status, err_message) if p]
                detail_suffix = f" ({': '.join(detail_parts)})" if detail_parts else ""
                if res.status_code in (429, 500, 502, 503, 504):
                    raise LLMProviderError(
                        f"Gemini temporary error (HTTP {res.status_code}){detail_suffix}.",
                        provider=self.name,
                        retryable=True,
                    )
                raise LLMProviderError(
                    f"Gemini rejected request (HTTP {res.status_code}){detail_suffix}.",
                    provider=self.name,
                    retryable=False,
                )

            data = res.json()
            try:
                raw_text = data["candidates"][0]["content"]["parts"][0]["text"]
            except (KeyError, IndexError, TypeError) as exc:
                raise LLMProviderError(
                    "Malformed response payload from Gemini.", provider=self.name, retryable=False
                ) from exc

            usage = data.get("usageMetadata") or {}
            p_tok = int(usage.get("promptTokenCount", 0))
            c_tok = int(usage.get("candidatesTokenCount", 0))
            t_tok = int(usage.get("totalTokenCount", p_tok + c_tok))
            return LLMResult(
                raw_text=raw_text,
                provider=self.name,
                model=self.model,
                prompt_tokens=p_tok,
                completion_tokens=c_tok,
                total_tokens=t_tok,
                estimated_cost_usd=estimate_cost_usd(self.model, p_tok, c_tok),
            )

        return self._run_with_retries(_call)


def get_llm_provider(provider_name: str | None = None) -> LLMProvider:
    name = (provider_name or settings.LLM_PROVIDER).strip().lower()
    if name == "openai":
        return OpenAIProvider()
    if name == "gemini":
        return GeminiProvider()
    raise LLMProviderError(f"Unsupported LLM provider: {name}", provider=name, retryable=False)
