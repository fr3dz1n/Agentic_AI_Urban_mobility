"""llm_config.py: Cloud-first, provider-agnostic CrewAI LLM loader with free-tier controls."""
import os
from dotenv import load_dotenv
from crewai import LLM

# override=True ensures stale shell env vars never shadow .env
load_dotenv(override=True)


def get_max_rpm() -> int:
    """Reads LLM_MAX_RPM from .env (default 8 to stay safely under 10-15 RPM free tiers)."""
    try:
        return max(1, int(os.getenv("LLM_MAX_RPM", "8").strip()))
    except ValueError:
        return 8


def get_crew_llm(temperature: float = 0.1) -> LLM:
    """
    Returns a CrewAI LLM instance configured entirely from .env:
      - LLM_MODEL: e.g. 'gemini/gemini-2.5-flash-lite', 'openai/gpt-4o-mini', 'groq/llama-3.3-70b-versatile'
      - LLM_API_KEY: provider API key
      - LLM_BASE_URL: optional custom/OpenAI-compatible endpoint URL
      - LLM_MAX_TOKENS: output token cap per call (default 700)
    """
    raw_model = os.getenv("LLM_MODEL", "gemini/gemini-2.5-flash-lite").strip()
    api_key = os.getenv("LLM_API_KEY", "").strip()
    base_url = os.getenv("LLM_BASE_URL", "").strip()

    try:
        max_tokens = int(os.getenv("LLM_MAX_TOKENS", "700").strip())
    except ValueError:
        max_tokens = 700

    if not api_key or "paste-your" in api_key.lower():
        raise ValueError(
            "LLM_API_KEY is missing or still a placeholder in .env. "
            "Set LLM_MODEL and LLM_API_KEY in .env before running."
        )

    # If a custom base_url is provided without a provider prefix, route via OpenAI-compatible REST
    known_prefixes = ("gemini/", "openai/", "groq/", "anthropic/", "ollama/", "openrouter/")
    if raw_model.startswith(known_prefixes):
        model_id = raw_model
    elif base_url:
        model_id = f"openai/{raw_model}"
    else:
        model_id = raw_model

    # CrewAI appends /v1 automatically for native 'ollama/' models
    if model_id.startswith("ollama/") and base_url.endswith("/v1"):
        base_url = base_url[:-3]

    kwargs = {
        "model": model_id,
        "api_key": api_key,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "timeout": 120,
    }
    if base_url:
        kwargs["base_url"] = base_url

    return LLM(**kwargs)
