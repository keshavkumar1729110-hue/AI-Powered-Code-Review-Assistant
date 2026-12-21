"""Modular LLM provider abstraction with tiered routing and token budget enforcement."""

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx

from backend.core.config import get_settings
from backend.core.logging import get_logger

logger = get_logger(__name__)

ModelTier = Literal["fast", "reasoning"]


@dataclass
class LLMResponse:
    content: str
    parsed_json: dict[str, Any] | None
    prompt_tokens: int
    completion_tokens: int
    model: str
    provider: str


@dataclass
class TokenUsageTracker:
    budget_tokens: int = 40000
    prompt_tokens: int = 0
    completion_tokens: int = 0
    calls: int = 0
    models_used: list[str] = field(default_factory=list)
    mode: str = "deterministic_fallback"

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    @property
    def budget_remaining(self) -> int:
        return max(0, self.budget_tokens - self.total_tokens)

    def record(self, resp: LLMResponse) -> None:
        self.prompt_tokens += resp.prompt_tokens
        self.completion_tokens += resp.completion_tokens
        self.calls += 1
        if resp.model and resp.model not in self.models_used:
            self.models_used.append(resp.model)
        if resp.provider != "disabled":
            self.mode = f"llm:{resp.provider}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "budget_tokens": self.budget_tokens,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "calls": self.calls,
            "models_used": self.models_used,
        }


def _safe_parse_json(raw: str) -> dict[str, Any] | None:
    text = raw.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3:
            text = "\n".join(lines[1:-1]).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {"items": parsed}
    except json.JSONDecodeError:
        return None


class LLMProvider(ABC):
    """Abstract base for interchangeable LLM backends."""

    provider_name: str = "abstract"

    @property
    def is_enabled(self) -> bool:
        return True

    @abstractmethod
    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        raise NotImplementedError


class DisabledLLMProvider(LLMProvider):
    """Graceful deterministic fallback when no LLM API key is configured."""

    provider_name = "disabled"

    @property
    def is_enabled(self) -> bool:
        return False

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        return LLMResponse(
            content="{}",
            parsed_json={},
            prompt_tokens=0,
            completion_tokens=0,
            model="deterministic-fallback",
            provider=self.provider_name,
        )


class OpenAICompatibleProvider(LLMProvider):
    """Adapter for OpenAI and OpenAI-compatible endpoints (vLLM, Azure, OpenRouter)."""

    provider_name = "openai"

    def __init__(self, api_key: str, base_url: str = "https://api.openai.com/v1") -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                f"{self.base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": model,
                    "temperature": 0.1,
                    "max_tokens": max_tokens,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage") or {}
        return LLMResponse(
            content=content,
            parsed_json=_safe_parse_json(content),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            model=model,
            provider=self.provider_name,
        )


class AnthropicProvider(LLMProvider):
    """Adapter for Anthropic Messages API."""

    provider_name = "anthropic"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "system": system_prompt,
                    "max_tokens": max_tokens,
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": user_prompt}],
                },
            )
            resp.raise_for_status()
            data = resp.json()

        blocks = data.get("content") or []
        content = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        usage = data.get("usage") or {}
        return LLMResponse(
            content=content,
            parsed_json=_safe_parse_json(content),
            prompt_tokens=int(usage.get("input_tokens") or 0),
            completion_tokens=int(usage.get("output_tokens") or 0),
            model=model,
            provider=self.provider_name,
        )


class GeminiProvider(LLMProvider):
    """Adapter for Google Gemini generateContent REST API."""

    provider_name = "gemini"

    def __init__(self, api_key: str, transport: httpx.BaseTransport | None = None) -> None:
        self.api_key = api_key
        self.transport = transport

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        model: str,
        max_tokens: int = 1200,
    ) -> LLMResponse:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        with httpx.Client(timeout=30.0, transport=self.transport) as client:
            resp = client.post(
                url,
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": [{"parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "maxOutputTokens": max_tokens,
                        "responseMimeType": "application/json",
                    },
                },
            )
            resp.raise_for_status()
            data = resp.json()

        candidates = data.get("candidates") or []
        parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
        content = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            content=content,
            parsed_json=_safe_parse_json(content),
            prompt_tokens=int(usage.get("promptTokenCount") or 0),
            completion_tokens=int(usage.get("candidatesTokenCount") or 0),
            model=model,
            provider=self.provider_name,
        )


class ModelRouter:
    """Routes specialist agent requests to tiered models with budget caps and fallbacks."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        fast_model: str | None = None,
        reasoning_model: str | None = None,
        token_budget: int = 40000,
    ) -> None:
        settings = get_settings()
        self.fast_model = fast_model or settings.llm_fast_model
        self.reasoning_model = reasoning_model or settings.llm_reasoning_model
        self.tracker = TokenUsageTracker(budget_tokens=token_budget)

        if provider is not None:
            self.provider = provider
        else:
            self.provider = self._build_provider_from_settings()

    @staticmethod
    def _build_provider_from_settings() -> LLMProvider:
        settings = get_settings()
        api_key = settings.llm_api_key.strip()
        if not api_key:
            return DisabledLLMProvider()
        name = settings.llm_provider.lower().strip()
        if name == "anthropic":
            return AnthropicProvider(api_key)
        if name == "gemini":
            return GeminiProvider(api_key)
        return OpenAICompatibleProvider(api_key)

    @property
    def is_llm_active(self) -> bool:
        return self.provider.is_enabled

    def invoke_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tier: ModelTier = "fast",
        max_tokens: int = 1200,
    ) -> LLMResponse:
        if not self.provider.is_enabled or self.tracker.budget_remaining < 200:
            return DisabledLLMProvider().complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model="deterministic-fallback",
                max_tokens=max_tokens,
            )

        model = self.reasoning_model if tier == "reasoning" else self.fast_model
        try:
            resp = self.provider.complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model=model,
                max_tokens=max_tokens,
            )
            self.tracker.record(resp)
            return resp
        except (httpx.HTTPError, ValueError, KeyError, RuntimeError, OSError) as exc:
            logger.warning(
                "LLM provider call failed; falling back to deterministic pipeline",
                extra={"extra_data": {"provider": self.provider.provider_name, "error": str(exc)}},
            )
            return DisabledLLMProvider().complete_json(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model="deterministic-fallback",
                max_tokens=max_tokens,
            )
