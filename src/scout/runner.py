"""Thin helpers to drive the graph from a CLI, a web server or tests.

A run is identified by ``thread_id``. When the graph hits ``interrupt()`` the checkpoint
is saved under that thread; ``resume`` continues the same thread with ``Command(resume=...)``.

Both helpers stream node updates, so callers can show live progress through ``on_step``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Callable, Optional

from langgraph.types import Command

from .config import ScoutContext
from .schemas import MarketBrief

STEP_LABELS = {
    "intake": "Read the request",
    "check_clarity": "Checked whether the request is clear",
    "clarify": "Got your answers",
    "plan_search": "Planned the search",
    "approve_plan": "Search plan confirmed",
    "fetch_postings": "Fetched postings from the jobs API",
    "assess_coverage": "Filtered to relevant postings",
    "broaden_search": "Too few postings, broadening the search",
    "extract_skills": "Extracted skills from a batch of postings",
    "analyse": "Computed demand, pay and skill statistics",
    "write_brief": "Wrote the brief",
}


def describe_step(node: str, update: Any) -> str:
    """One human-readable progress line for a finished node."""
    label = STEP_LABELS.get(node, node)
    u = update if isinstance(update, dict) else {}
    try:
        if node == "fetch_postings":
            calls = len(u.get("search_attempts", []))
            errors = sum(1 for a in u.get("search_attempts", []) if a.error)
            label += f" ({calls} searches, {len(u.get('postings', []))} unique postings so far" + (f", {errors} failed" if errors else "") + ")"
        elif node == "assess_coverage":
            label += f" ({u['coverage']['relevant']} relevant)"
        elif node == "plan_search":
            p = u["search_plan"]
            label += f": {', '.join(p.title_variants[:3])} in {p.location or p.country_code.upper()}"
        elif node == "extract_skills":
            label += f" (batch {u['batches'][0] + 1})"
    except Exception:  # noqa: BLE001 - progress text must never break a run
        pass
    return label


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


def _drive(graph, payload: Any, thread_id: str, context: ScoutContext,
           on_step: Optional[Callable[[str], None]]) -> StepResult:
    cfg = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
    for chunk in graph.stream(payload, config=cfg, context=context, stream_mode="updates"):
        if on_step is None:
            continue
        for node, update in chunk.items():
            if node != "__interrupt__":
                on_step(describe_step(node, update))
    snap = graph.get_state(cfg)
    intr = snap.interrupts[0].value if snap.interrupts else None
    v = snap.values
    return StepResult(thread_id, intr, v.get("brief"), v.get("brief_markdown"), v)


def start(graph, request: Any, context: ScoutContext, thread_id: str | None = None,
          overrides: dict | None = None, on_step: Optional[Callable[[str], None]] = None) -> StepResult:
    """``overrides`` carries form fields (seniority, work_mode, currency) separately from the
    free-text request, so they are applied as structured values instead of being parsed."""
    thread_id = thread_id or f"run-{uuid.uuid4().hex[:10]}"
    payload: dict = {"raw_request": request}
    if overrides := {k: v for k, v in (overrides or {}).items() if v}:
        payload["request_overrides"] = overrides
    return _drive(graph, payload, thread_id, context, on_step)


def resume(graph, thread_id: str, answer: Any, context: ScoutContext,
           on_step: Optional[Callable[[str], None]] = None) -> StepResult:
    return _drive(graph, Command(resume=answer), thread_id, context, on_step)
