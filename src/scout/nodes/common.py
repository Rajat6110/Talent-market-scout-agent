"""Helpers shared by nodes: dependency lookup and a safe structured-output call."""

from __future__ import annotations

import logging
from typing import Callable, Optional, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.runtime import Runtime
from pydantic import BaseModel

from ..config import ScoutContext
from ..llm import default_llm
from ..prompts import with_input
from ..tools import default_jobs_client

log = logging.getLogger("scout")
T = TypeVar("T", bound=BaseModel)


def ctx(runtime: Optional[Runtime]) -> ScoutContext:
    c = getattr(runtime, "context", None)
    return c if isinstance(c, ScoutContext) else ScoutContext()


def get_llm(runtime: Optional[Runtime]):
    return ctx(runtime).llm or default_llm()


def get_jobs(runtime: Optional[Runtime]):
    c = ctx(runtime)
    if c.jobs is None:
        c.jobs = default_jobs_client()
    return c.jobs


def call_structured(llm, schema: type[T], system: str, human: str, payload: dict,
                    fallback: Callable[[], T], label: str, extra_messages: list | None = None) -> tuple[T, Optional[str]]:
    """Invoke ``llm.structured(schema)``; on any failure use the deterministic fallback.

    The provider already retries and falls back to a second model; reaching ``fallback``
    here means both failed. Returns (result, warning-or-None).
    """
    messages = [SystemMessage(system), HumanMessage(with_input(human, payload)), *(extra_messages or [])]
    try:
        out = llm.structured(schema).invoke(messages)
        if isinstance(out, dict):
            out = schema.model_validate(out)
        if not isinstance(out, schema):
            raise ValueError(f"expected {schema.__name__}, got {type(out).__name__}")
        return out, None
    except Exception as e:  # noqa: BLE001 - any LLM/parse failure degrades to rules, never crashes
        log.warning("%s: LLM failed (%s); using rule-based fallback", label, e)
        detail = str(e).replace("\n", " ")[:160]
        return fallback(), f"{label}: LLM call failed ({type(e).__name__}: {detail}); used rule-based fallback."
