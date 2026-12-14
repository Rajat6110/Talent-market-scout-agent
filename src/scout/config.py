"""Configuration: environment variables, model names and every tunable threshold.

All thresholds that shape the brief live here so they can be justified in one place
(see README "Confidence and outlook rules").
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------- credentials / models
def adzuna_credentials() -> tuple[str | None, str | None]:
    return os.getenv("ADZUNA_APP_ID") or None, os.getenv("ADZUNA_APP_KEY") or None


def offline_mode() -> bool:
    """True when the agent should use bundled fixtures + the scripted LLM (no keys)."""
    return _bool("SCOUT_OFFLINE", False)


LLM_TEMPERATURE = 0.0
LLM_TIMEOUT_S = 30          # per LLM request; a hung or rate-limited call fails fast and falls back
LLM_BUSY_RETRY_WAITS_S = (2.0, 5.0)  # waits before retrying a model that answers 503 "busy"/"overloaded"
LLM_MAX_RETRIES = 0         # no hidden SDK retries: a slow model is skipped, not waited on again
GEMINI_THINKING_LEVEL = os.getenv("GEMINI_THINKING_LEVEL", "low")   # Gemini 3 defaults to long thinking

# Supported LLM providers. Pick one with LLM_PROVIDER (anthropic | openai | gemini | auto).
# "auto" uses the first provider whose API key is set. Each provider's main and fallback
# model can be overridden with <PREFIX>_MODEL / <PREFIX>_FALLBACK_MODEL, e.g. OPENAI_MODEL.
PROVIDERS: dict[str, dict] = {
    "anthropic": {"label": "Anthropic Claude", "lc": "anthropic", "key_env": "ANTHROPIC_API_KEY",
                  "model": "claude-sonnet-5-5", "fallback": "claude-haiku-5-5"},
    "openai": {"label": "OpenAI GPT", "lc": "openai", "key_env": "OPENAI_API_KEY",
               "model": "gpt-6.2-sol", "fallback": "gpt-6-luna"},
    "gemini": {"label": "Google Gemini", "lc": "google_genai", "key_env": "GOOGLE_API_KEY",
               "model": "gemini-3.8-flash", "fallback": "gemini-3.6-flash,gemini-3.5-flash-lite"},
}


@dataclass
class LLMSettings:
    provider: str
    model: str            # LangChain "provider:model" string
    fallback: str | None
    key_env: str

    @property
    def has_key(self) -> bool:
        return bool(os.getenv(self.key_env) or (self.provider == "gemini" and os.getenv("GEMINI_API_KEY")))


def providers_with_keys() -> list[str]:
    return [p for p in PROVIDERS if llm_settings(p).has_key]


def llm_settings(provider: str | None = None) -> LLMSettings:
    """Resolve the provider and models from an explicit choice or the environment."""
    choice = (provider or os.getenv("LLM_PROVIDER") or "auto").strip().lower()
    if choice == "google":
        choice = "gemini"
    if choice not in PROVIDERS:
        choice = next((p for p in PROVIDERS if os.getenv(PROVIDERS[p]["key_env"])
                       or (p == "gemini" and os.getenv("GEMINI_API_KEY"))), "anthropic")
    spec = PROVIDERS[choice]
    prefix = choice.upper()
    model = os.getenv(f"{prefix}_MODEL", spec["model"])
    fallback = os.getenv(f"{prefix}_FALLBACK_MODEL", spec["fallback"])
    return LLMSettings(choice, f"{spec['lc']}:{model}", f"{spec['lc']}:{fallback}" if fallback else None, spec["key_env"])


# ---------------------------------------------------------------- graph limits
MAX_CLARIFY_ROUNDS = 2          # clarifying pauses before proceeding with stated defaults
MAX_BROADEN_RETRIES = 2         # spec: broaden the search at most twice
MAX_TOOL_ROUNDS = 4             # model <-> tool turns inside one fetch_postings visit
MAX_TOOL_CALLS_PER_FETCH = 14   # hard budget on Adzuna calls per fetch visit (free tier ~250/day)

# ---------------------------------------------------------------- search defaults
ADZUNA_RESULTS_PER_PAGE = 50    # Adzuna maximum
ADZUNA_TIMEOUT_S = 10.0
ADZUNA_MAX_ATTEMPTS = 3         # tenacity: total attempts on 429 / 5xx / timeout
ADZUNA_PARALLEL_CALLS = 4       # tool calls from one model turn run concurrently
MAX_CONSECUTIVE_API_FAILURES = 3  # circuit breaker: stop calling an API that keeps failing
DEFAULT_MAX_DAYS_OLD = 30
DEFAULT_TARGET_POSTINGS = 100
MAX_TARGET_POSTINGS = 400
MIN_RELEVANT_POSTINGS = 20      # below this after dedupe -> broaden

# ---------------------------------------------------------------- analysis
SKILL_BATCH_SIZE = 100          # postings per skill-extraction LLM call (fanned out with Send); keeps
                                # a typical run to 1-2 calls, which matters on free-tier rate limits
LARGE_SAMPLE_THRESHOLD = 200    # spec edge case: "more than 200 postings"
MIN_DISCLOSED_FOR_BAND = 5      # fewer disclosed salaries -> no salary band from disclosed pay
HOURS_PER_YEAR = 2080
DAYS_PER_YEAR = 260
MONTHS_PER_YEAR = 12

# ---------------------------------------------------------------- confidence (see README)
CONF_HIGH_MIN = 30              # >= 30 supporting postings and consistent -> High
CONF_MEDIUM_MIN = 10            # 10-29, or >= 30 but mixed -> Medium; < 10 -> Low
SALARY_DISPERSION_MIXED = 0.6   # IQR / median above this = "mixed" pay signal

# ---------------------------------------------------------------- outlook (see README)
OUTLOOK_FAVOURABLE_MAX = 35     # pressure score < 35 -> Favourable
OUTLOOK_COMPETITIVE_MAX = 72    # 35-71 -> Competitive; >= 72 -> Hard to fill
THIN_MARKET_POSTINGS = 10       # fewer relevant postings -> scarcity, Hard to fill (Low confidence)


@dataclass
class ScoutContext:
    """Per-run runtime context (not checkpointed). Injected into nodes as ``runtime.context``.

    ``llm`` and ``jobs`` are dependency-injection hooks: tests and offline mode pass a
    scripted LLM and a fixture-backed jobs client; live runs build real ones from env.
    """

    user_id: str = "anonymous"
    require_plan_approval: bool = False
    llm: object | None = None          # scout.llm.LLMProvider
    jobs: object | None = None         # scout.tools.JobsClient
    extra: dict = field(default_factory=dict)
