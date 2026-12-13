"""Thin helpers to drive the graph from a CLI, the Streamlit app or tests.

A run is identified by ``thread_id``. When the graph hits ``interrupt()`` the checkpoint
is saved under that thread; ``resume`` continues the same thread with ``Command(resume=...)``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Optional

from langgraph.types import Command

from .config import ScoutContext
from .schemas import MarketBrief


@dataclass
class StepResult:
    thread_id: str
    interrupt: Optional[dict]          # payload from interrupt(), when paused
    brief: Optional[MarketBrief]
    markdown: Optional[str]
    state: dict

    @property
    def paused(self) -> bool:
        return self.interrupt is not None


def _result(graph, thread_id: str, out: dict) -> StepResult:
    intr = out.get("__interrupt__") if isinstance(out, dict) else None
    payload = intr[0].value if intr else None
    state = graph.get_state({"configurable": {"thread_id": thread_id}}).values
    return StepResult(thread_id, payload, state.get("brief"), state.get("brief_markdown"), state)


def start(graph, request: Any, context: ScoutContext, thread_id: str | None = None,
          overrides: dict | None = None) -> StepResult:
    """``overrides`` carries form fields (seniority, work_mode, currency) separately from the
    free-text request, so they are applied as structured values instead of being parsed."""
    thread_id = thread_id or f"run-{uuid.uuid4().hex[:10]}"
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
    payload = {"raw_request": request}
    if overrides := {k: v for k, v in (overrides or {}).items() if v}:
        payload["request_overrides"] = overrides
    out = graph.invoke(payload, config=cfg, context=context)
    return _result(graph, thread_id, out)


def resume(graph, thread_id: str, answer: Any, context: ScoutContext) -> StepResult:
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
    out = graph.invoke(Command(resume=answer), config=cfg, context=context)
    return _result(graph, thread_id, out)
