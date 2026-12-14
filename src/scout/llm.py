"""LLM access behind one small interface.

``LLMProvider`` wraps any LangChain chat model ("provider:model" via ``init_chat_model``):
* ``structured(Schema)``  -> ``with_structured_output(Schema)``, retried once on malformed output,
  then the fallback model, under a per-run circuit breaker
* ``with_tools(tools)``    -> ``bind_tools(tools)`` with the same retry, fallback and breaker

``ScriptedLLM`` exposes the same interface but answers with the deterministic rules in
``heuristics.py``. It powers the keyless offline demo and the test-suite.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Sequence

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.runnables import Runnable, RunnableLambda

from . import config, heuristics
from .prompts import read_input
from .schemas import (
    BriefDraft,
    BroadenPlan,
    ClarityCheck,
    Fact,
    HiringOutlook,
    HiringRequest,
    SearchPlan,
    SkillBatch,
)

def missing_llm_key(provider: str | None = None) -> str | None:
    """Name of the missing API-key env var for the chosen provider, or None if it is set."""
    s = config.llm_settings(provider)
    return None if s.has_key else s.key_env


_BUSY = re.compile(r"\b(503|529)\b|UNAVAILABLE|overloaded|high demand", re.I)


def _is_busy(e: Exception) -> bool:
    """A transient 'server busy' answer (not a timeout, quota or auth error): worth one quick retry."""
    return bool(_BUSY.search(f"{type(e).__name__} {e}"))


class LLMProvider:
    """Real LLM: a primary model plus an optional cheaper fallback, under a strict time budget.

    Speed rules (a slow or rate-limited model must never stall a run for minutes):
    * each request has a short timeout (``LLM_TIMEOUT_S``) and no hidden SDK retries;
    * only malformed output is retried (once); timeouts, 429s and API errors are not;
    * a per-run circuit breaker: once a model fails for a non-parse reason it is skipped for
      the rest of the run, and once both have failed every later call goes straight to the
      rule-based fallback in the calling node.
    """

    def __init__(self, primary, fallback=None, name: str = "llm"):
        """``fallback`` is one backup model or a list of them, tried in order."""
        backups = [m for m in (fallback if isinstance(fallback, (list, tuple)) else [fallback]) if m is not None]
        self.primary, self.fallbacks, self.name = primary, backups, name
        self.fallback = backups[0] if backups else None
        self.dead: set[str] = set()          # models ("primary", "fallback", "fallback2"...) skipped for this run

    @staticmethod
    def _model_kwargs(provider: str) -> dict:
        kw = {"temperature": config.LLM_TEMPERATURE, "timeout": config.LLM_TIMEOUT_S, "max_retries": config.LLM_MAX_RETRIES}
        if provider == "gemini":
            kw["thinking_level"] = config.GEMINI_THINKING_LEVEL   # Gemini 3 thinks at length by default
        return kw

    @classmethod
    def _build(cls, provider: str | None, extra: dict) -> "LLMProvider":
        from langchain.chat_models import init_chat_model

        s = config.llm_settings(provider)
        kw = {**cls._model_kwargs(s.provider), **extra}
        primary = init_chat_model(s.model, **kw)
        names = [f for f in (s.fallback or "").split(",") if f and f != s.model]
        lc = s.model.split(":", 1)[0] + ":" if ":" in s.model else ""
        names = [n if ":" in n else lc + n for n in names]
        backups = [init_chat_model(n, **kw) for n in names]
        label = s.model + (f" (fallback {', '.join(n.split(':')[-1] for n in names)})" if names else "")
        return cls(primary, backups, name=label)

    @classmethod
    def from_env(cls, provider: str | None = None) -> "LLMProvider":
        """Build the chosen provider's main + fallback models (anthropic, openai or gemini)."""
        s = config.llm_settings(provider)
        if s.provider == "gemini" and not os.getenv("GOOGLE_API_KEY") and os.getenv("GEMINI_API_KEY"):
            os.environ["GOOGLE_API_KEY"] = os.environ["GEMINI_API_KEY"]
        return cls._build(provider, {})

    @classmethod
    def from_key(cls, provider: str, api_key: str) -> "LLMProvider":
        """Same as ``from_env`` but with a key supplied for one run (the web page's key form).

        The key is passed straight to the chat model; it is never written to the environment.
        """
        return cls._build(provider, {"api_key": api_key})

    def _guarded(self, build) -> Runnable:
        """Try the primary, then the fallback, skipping any model that already failed this run."""
        chains = [("primary", build(self.primary))]
        for i, m in enumerate(self.fallbacks):
            chains.append(("fallback" if i == 0 else f"fallback{i + 1}", build(m)))

        def run(inp):
            last: Exception | None = None
            for which, chain in chains:
                if which in self.dead:
                    continue
                waits = list(config.LLM_BUSY_RETRY_WAITS_S)
                while True:
                    try:
                        return chain.invoke(inp)
                    except ValueError as e:      # malformed output: already retried once; try the next model
                        last = e
                        break
                    except Exception as e:  # noqa: BLE001 - timeout, rate limit, auth, model not found
                        last = e
                        if waits and _is_busy(e):
                            time.sleep(waits.pop(0))   # "model overloaded" spikes pass quickly: short waits
                            continue
                        self.dead.add(which)     # don't wait on this model again in this run
                        break
            raise last or RuntimeError("LLM unavailable for the rest of this run (earlier calls failed)")

        return RunnableLambda(run)

    @staticmethod
    def _retry_parse(chain: Runnable) -> Runnable:
        # Retry once on malformed output only (OutputParserException and ValidationError are ValueErrors).
        return chain.with_retry(stop_after_attempt=2, retry_if_exception_type=(ValueError,))

    def structured(self, schema: type) -> Runnable:
        return self._guarded(lambda m: self._retry_parse(m.with_structured_output(schema)))

    def with_tools(self, tools: Sequence[Any]) -> Runnable:
        return self._guarded(lambda m: self._retry_parse(m.bind_tools(tools)))


# ---------------------------------------------------------------------------- scripted
def _last_human(messages: list[BaseMessage]) -> str:
    """Content of the latest human message that carries an <input> payload."""
    for m in reversed(messages):
        if isinstance(m, HumanMessage):
            text = m.content if isinstance(m.content, str) else str(m.content)
            if "<input>" in text:
                return text
    return ""


_SUMMARY_RE = re.compile(r"^(\d+) postings on page (\d+) .*more pages: (yes|no)", re.S)


class ScriptedLLM:
    """Deterministic stand-in for an LLM (offline demo + tests). Same interface as LLMProvider."""

    name = "scripted (rule-based, offline)"

    def __init__(self, overrides: dict[type, Any] | None = None):
        # overrides: schema -> callable(payload) or exception instance, to simulate failures in tests
        self.overrides = overrides or {}
        self.calls: list[str] = []

    def structured(self, schema: type) -> Runnable:
        return RunnableLambda(lambda msgs: self._structured(schema, msgs), name=f"scripted_{schema.__name__}")

    def with_tools(self, tools: Sequence[Any]) -> Runnable:
        return RunnableLambda(self._tool_turn, name="scripted_tools")

    # -- structured output
    def _structured(self, schema: type, messages: list[BaseMessage]):
        self.calls.append(schema.__name__)
        payload = read_input(_last_human(messages))
        if schema in self.overrides:
            o = self.overrides[schema]
            if isinstance(o, Exception):
                raise o
            return o(payload)
        if schema is HiringRequest:
            return heuristics.parse_request(payload.get("text", ""))
        if schema is ClarityCheck:
            return heuristics.clarity_check(HiringRequest(**payload["request"]), payload.get("clarification_log", []),
                                            payload.get("rounds_used", 0))
        if schema is SearchPlan:
            return heuristics.search_plan(HiringRequest(**payload["request"]))
        if schema is BroadenPlan:
            return heuristics.broaden_plan(SearchPlan(**payload["plan"]), HiringRequest(**payload["request"]), payload.get("retry", 1))
        if schema is SkillBatch:
            return heuristics.skills_for(payload["postings"])
        if schema is BriefDraft:
            return heuristics.brief_draft([Fact(**f) for f in payload["facts"]], HiringOutlook(**payload["outlook"]),
                                          payload.get("top_titles", []), HiringRequest(**payload["request"]))
        raise NotImplementedError(schema)

    # -- tool calling: page through each title variant until the target is reached
    def _tool_turn(self, messages: list[BaseMessage]) -> AIMessage:
        self.calls.append("tools")
        payload = read_input(_last_human(messages))
        plan = payload["plan"]
        target = plan["target_postings"]
        searched = {tuple(x) for x in payload.get("already_searched", [])}
        ais = [m for m in messages if isinstance(m, AIMessage)]
        n = len(ais)
        if not ais:
            calls = []
            for v in plan["title_variants"]:
                args = {"what": v, "where": plan["location"], "country": plan["country_code"],
                        "max_days_old": plan["max_days_old"], "page": 1}
                if (v.lower(), plan["location"].lower(), plan["max_days_old"], 1) not in searched:
                    calls.append(args)
            if not calls:
                return AIMessage(content="Every planned query was already searched.")
            return AIMessage(content="", tool_calls=[{"name": "search_jobs", "args": a, "id": f"call_{n}_{i}"} for i, a in enumerate(calls)])
        args_by_id = {tc["id"]: tc["args"] for m in ais for tc in m.tool_calls}
        collected = payload.get("already_have", 0)
        last_tools: list[ToolMessage] = []
        for m in messages:
            if isinstance(m, ToolMessage):
                mm = _SUMMARY_RE.match(m.content)
                if mm:
                    collected += int(mm.group(1))
        for m in reversed(messages):
            if isinstance(m, ToolMessage):
                last_tools.append(m)
            elif isinstance(m, AIMessage):
                break
        if collected >= target:
            return AIMessage(content=f"Target reached with about {collected} postings.")
        calls = []
        for tm in last_tools:
            mm = _SUMMARY_RE.match(tm.content)
            if mm and mm.group(3) == "yes" and tm.tool_call_id in args_by_id:
                a = dict(args_by_id[tm.tool_call_id])
                a["page"] = int(mm.group(2)) + 1
                calls.append(a)
        if not calls:
            return AIMessage(content=f"No more pages available; fetched about {collected} postings.")
        return AIMessage(content="", tool_calls=[{"name": "search_jobs", "args": a, "id": f"call_{n}_{i}"} for i, a in enumerate(calls)])


_default: Any = None


def default_llm(provider: str | None = None):
    """Scripted LLM in offline mode, otherwise the chosen provider (built once per provider)."""
    global _default
    if config.offline_mode():
        return ScriptedLLM()
    key = config.llm_settings(provider).provider
    if not isinstance(_default, dict):
        _default = {}
    if key not in _default:
        _default[key] = LLMProvider.from_env(key)
    return _default[key]
