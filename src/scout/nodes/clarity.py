"""check_clarity (LLM judgement), clarify (the human pause) and the first router."""

from __future__ import annotations

from typing import Literal

from langgraph.runtime import Runtime
from langgraph.types import interrupt

from .. import config, heuristics
from ..config import ScoutContext
from ..prompts import CLARITY_HUMAN, CLARITY_SYSTEM
from ..schemas import ClarityCheck, ClarifyingQuestion
from ..state import ScoutState
from .common import call_structured, get_llm


def check_clarity(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    req = state["request"]
    log = state.get("clarification_log", [])
    rounds = state.get("clarify_rounds", 0)
    payload = {"request": req.model_dump(), "clarification_log": log, "rounds_used": rounds,
               "rounds_left": config.MAX_CLARIFY_ROUNDS - rounds}
    check, warn = call_structured(get_llm(runtime), ClarityCheck, CLARITY_SYSTEM, CLARITY_HUMAN, payload,
                                  lambda: heuristics.clarity_check(req, log, rounds), "check_clarity")
    warnings = [warn] if warn else []
    refined = check.refined_request
    # never lose fields the user (or stored prefs) already set
    for f in ("currency", "seniority", "work_mode", "country_code"):
        if getattr(refined, f) is None and getattr(req, f) is not None:
            setattr(refined, f, getattr(req, f))
    if not refined.role.strip():
        refined.role = req.role
    refined.country_code = refined.country_code or heuristics.country_for(refined.location)
    if not check.is_clear and not check.questions:
        # an "unclear" verdict without questions would loop forever: ask a generic one
        check.questions = [ClarifyingQuestion(field="other", question="Can you describe the role and location more specifically?",
                                              why="The request is too vague to search reliably.")]
    out = {"clarity": check, "request": refined, "warnings": warnings}
    if not check.is_clear and rounds >= config.MAX_CLARIFY_ROUNDS:
        out["assumptions"] = check.assumptions_if_proceeding or [
            f"Proceeded with '{refined.role}' in '{refined.location or 'the whole country'}' after {rounds} clarification rounds."]
        out["warnings"] = warnings + [f"Request still ambiguous after {rounds} clarification rounds; proceeded with stated defaults."]
        if refined.country_code is None:
            refined.country_code = "us"
            out["assumptions"].append("Country could not be determined; defaulted to the United States.")
    return out


def route_after_clarity(state: ScoutState) -> Literal["clarify", "plan_search"]:
    """Decision 1: clear (or out of clarification rounds) -> plan the search; otherwise pause and ask."""
    if state["clarity"].is_clear or state.get("clarify_rounds", 0) >= config.MAX_CLARIFY_ROUNDS:
        return "plan_search"
    return "clarify"


def _normalise_answers(questions: list[ClarifyingQuestion], answers) -> list[dict]:
    """Accept answers as a dict (keyed by index, field or question text), a list, or a single string."""
    out = []
    for i, q in enumerate(questions):
        ans = ""
        if isinstance(answers, dict):
            for key in (str(i), i, q.field, q.question):
                if key in answers:
                    ans = answers[key]
                    break
        elif isinstance(answers, (list, tuple)):
            ans = answers[i] if i < len(answers) else ""
        elif isinstance(answers, str) and i == 0:
            ans = answers
        out.append({"question": q.question, "answer": str(ans or "").strip(), "field": q.field})
    return out


def clarify(state: ScoutState) -> dict:
    """Human-in-the-loop pause. Deliberately free of LLM calls and side effects: on resume
    LangGraph re-runs this node from the top, and ``interrupt`` then returns the answers."""
    check = state["clarity"]
    rounds = state.get("clarify_rounds", 0)
    answers = interrupt({
        "type": "clarification",
        "round": rounds + 1,
        "max_rounds": config.MAX_CLARIFY_ROUNDS,
        "reasoning": check.reasoning,
        "request": state["request"].model_dump(),
        "questions": [q.model_dump() for q in check.questions],
    })
    log = _normalise_answers(check.questions, answers)
    vague = [qa["question"] for qa in log if heuristics.is_vague_answer(qa["answer"])]
    warnings = [f"Vague or empty answer to: {q}" for q in vague]
    return {"clarification_log": log, "clarify_rounds": rounds + 1, "warnings": warnings}
