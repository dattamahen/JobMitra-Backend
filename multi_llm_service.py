"""
Multi-LLM Service — Cross-provider fallback chain.

Fallback order (per task_type):
  fast    : gemini-2.0-flash → gemini-1.5-flash → gemini-1.5-flash-lite → gpt-4o-mini → claude-3-haiku
  quality : gemini-1.5-pro   → gemini-2.0-flash → gpt-4o               → claude-3-5-sonnet
  lite    : gemini-1.5-flash-lite → gemini-2.0-flash → gpt-4o-mini     → claude-3-haiku

Providers are skipped silently if their API key is not configured.
All callers use the same generate() signature — no caller changes needed.
"""
import asyncio
import logging
from typing import Any

from config import settings

logger = logging.getLogger(__name__)

LLM_TIMEOUT = 30  # seconds per model attempt

# ---------------------------------------------------------------------------
# Model chains per task type
# Each entry: (provider_name, model_id)
# ---------------------------------------------------------------------------
_CHAINS: dict[str, list[tuple[str, str]]] = {
    "fast": [
        ("gemini",    "gemini-2.0-flash"),
        ("gemini",    "gemini-1.5-flash"),
        ("gemini",    "gemini-1.5-flash-lite"),
        ("openai",    "gpt-4o-mini"),
        ("anthropic", "claude-3-haiku-20240307"),
    ],
    "quality": [
        ("gemini",    "gemini-1.5-pro"),
        ("gemini",    "gemini-2.0-flash"),
        ("openai",    "gpt-4o"),
        ("anthropic", "claude-3-5-sonnet-20241022"),
    ],
    "lite": [
        ("gemini",    "gemini-1.5-flash-lite"),
        ("gemini",    "gemini-2.0-flash"),
        ("openai",    "gpt-4o-mini"),
        ("anthropic", "claude-3-haiku-20240307"),
    ],
}

# Errors that mean "this model is unavailable, try the next one"
_RETRYABLE_FRAGMENTS = ("503", "404", "overloaded", "rate_limit", "quota", "capacity")


def _is_retryable(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(f in msg for f in _RETRYABLE_FRAGMENTS)


# ---------------------------------------------------------------------------
# Lazy provider clients — initialised once, skipped if key missing
# ---------------------------------------------------------------------------
def _gemini_client():
    if not settings.GEMINI_API_KEY:
        return None
    from google import genai
    return genai.Client(api_key=settings.GEMINI_API_KEY)


def _openai_client():
    if not settings.OPENAI_API_KEY:
        return None
    from openai import AsyncOpenAI
    return AsyncOpenAI(api_key=settings.OPENAI_API_KEY)


def _anthropic_client():
    if not settings.ANTHROPIC_API_KEY:
        return None
    import anthropic
    return anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)


# Module-level singletons — created once on first use
_gemini  = None
_openai  = None
_claude  = None


def _get_clients() -> dict[str, Any]:
    global _gemini, _openai, _claude
    if _gemini is None:
        _gemini  = _gemini_client()
        _openai  = _openai_client()
        _claude  = _anthropic_client()
        _log_startup()
    return {"gemini": _gemini, "openai": _openai, "anthropic": _claude}


def _log_startup() -> None:
    status = {
        "Gemini":    "✓" if _gemini  else "✗ (GEMINI_API_KEY not set)",
        "OpenAI":    "✓" if _openai  else "✗ (OPENAI_API_KEY not set — fallback disabled)",
        "Anthropic": "✓" if _claude  else "✗ (ANTHROPIC_API_KEY not set — fallback disabled)",
    }
    for name, s in status.items():
        logger.info("MultiLLMService: %s %s", name, s)

    active = [m for p, m in _CHAINS["fast"] if _get_provider_client(p) is not None]
    logger.info("MultiLLMService: fast chain = %s", " → ".join(active))


def _get_provider_client(provider: str) -> Any:
    clients = _get_clients()
    return clients.get(provider)


# ---------------------------------------------------------------------------
# Per-provider call helpers
# ---------------------------------------------------------------------------
async def _call_gemini(client, model: str, prompt: str, temperature: float) -> str:
    from google.genai import types as genai_types
    config = genai_types.GenerateContentConfig(temperature=temperature)
    response = await asyncio.wait_for(
        asyncio.to_thread(
            client.models.generate_content,
            model=model,
            contents=prompt,
            config=config,
        ),
        timeout=LLM_TIMEOUT,
    )
    return response.text


async def _call_openai(client, model: str, prompt: str, temperature: float) -> str:
    response = await asyncio.wait_for(
        client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=temperature,
        ),
        timeout=LLM_TIMEOUT,
    )
    return response.choices[0].message.content


async def _call_anthropic(client, model: str, prompt: str, temperature: float) -> str:
    response = await asyncio.wait_for(
        client.messages.create(
            model=model,
            max_tokens=4096,
            temperature=temperature,
            messages=[{"role": "user", "content": prompt}],
        ),
        timeout=LLM_TIMEOUT,
    )
    return response.content[0].text


_CALLERS = {
    "gemini":    _call_gemini,
    "openai":    _call_openai,
    "anthropic": _call_anthropic,
}


# ---------------------------------------------------------------------------
# Public service
# ---------------------------------------------------------------------------
class MultiLLMService:
    """
    Central LLM router for all AI features.

    Usage:
        llm = MultiLLMService()
        result = await llm.generate(prompt)                        # fast (default)
        result = await llm.generate(prompt, task_type="quality")   # quality reasoning
        result = await llm.generate(prompt, task_type="lite")      # cheap extraction

    Returns:
        {"provider": str, "model": str, "content": str}
    """

    async def generate(
        self,
        prompt: str,
        provider: str = "gemini",    # kept for backward compat — ignored internally
        model: str = None,           # kept for backward compat — ignored internally
        temperature: float = 1.0,
        task_type: str = "fast",     # "fast" | "quality" | "lite"
    ) -> dict[str, Any]:
        """Generate a response, walking the fallback chain until one succeeds."""
        chain = _CHAINS.get(task_type, _CHAINS["fast"])
        last_error: Exception | None = None

        for provider_name, model_id in chain:
            client = _get_provider_client(provider_name)
            if client is None:
                continue  # key not configured — skip this tier

            caller = _CALLERS[provider_name]
            try:
                content = await caller(client, model_id, prompt, temperature)
                if (provider_name, model_id) != chain[0]:
                    logger.warning(
                        "MultiLLMService: primary unavailable, succeeded with %s/%s",
                        provider_name, model_id,
                    )
                return {"provider": provider_name, "model": model_id, "content": content}

            except asyncio.TimeoutError:
                logger.warning("MultiLLMService: %s/%s timed out", provider_name, model_id)
                last_error = Exception("AI service timed out.")
            except Exception as exc:
                if _is_retryable(exc):
                    logger.warning(
                        "MultiLLMService: %s/%s retryable error (%s), trying next",
                        provider_name, model_id, str(exc)[:80],
                    )
                    last_error = exc
                else:
                    logger.error("MultiLLMService: %s/%s non-retryable error: %s", provider_name, model_id, exc)
                    raise

        logger.error("MultiLLMService: all providers exhausted. Last error: %s", last_error)
        raise Exception("AI service is currently unavailable. Please try again later.")
