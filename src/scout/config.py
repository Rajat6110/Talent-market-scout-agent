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


LLM_MODEL = os.getenv("LLM_MODEL", "anthropic:claude-sonnet-5-5")
LLM_FALLBACK_MODEL = os.getenv("LLM_FALLBACK_MODEL", "anthropic:claude-haiku-5-5")
LLM_TEMPERATURE = 0.0


# ---------------------------------------------------------------- graph limits
MAX_CLARIFY_ROUNDS = 2          # clarifying pauses before proceeding with stated defaults
MAX_BROADEN_RETRIES = 2         # spec: broaden the search at most twice
MAX_TOOL_ROUNDS = 6             # model <-> tool turns inside one fetch_postings visit
MAX_TOOL_CALLS_PER_FETCH = 14   # hard budget on Adzuna calls per fetch visit (free tier ~250/day)

# ---------------------------------------------------------------- search defaults
ADZUNA_RESULTS_PER_PAGE = 50    # Adzuna maximum
ADZUNA_TIMEOUT_S = 10.0
ADZUNA_MAX_ATTEMPTS = 3         # tenacity: total attempts on 429 / 5xx / timeout
DEFAULT_MAX_DAYS_OLD = 30
DEFAULT_TARGET_POSTINGS = 100
MAX_TARGET_POSTINGS = 400
MIN_RELEVANT_POSTINGS = 20      # below this after dedupe -> broaden

# ---------------------------------------------------------------- analysis
SKILL_BATCH_SIZE = 40           # postings per skill-extraction LLM call (fanned out with Send)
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
OUTLOOK_FAVOURABLE_MAX = 40     # pressure score < 40 -> Favourable
OUTLOOK_COMPETITIVE_MAX = 65    # 40-64 -> Competitive; >= 65 -> Hard to fill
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
