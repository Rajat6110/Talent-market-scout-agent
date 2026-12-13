"""plan_search, approve_plan (optional pause), fetch_postings (tool calling),
assess_coverage, broaden_search and the second router."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Union

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.runtime import Runtime
from langgraph.types import Send, interrupt

from .. import config, heuristics
from ..analytics import dedupe, is_relevant
from ..config import ScoutContext
from ..prompts import (BROADEN_HUMAN, BROADEN_SYSTEM, FETCH_HUMAN, FETCH_SYSTEM, PLAN_HUMAN, PLAN_SYSTEM,
                       with_input)
from ..schemas import BroadenPlan, SearchAttempt, SearchPlan
from ..state import ScoutState
from ..tools import make_search_jobs_tool
from .common import call_structured, ctx, get_jobs, get_llm, log


# ---------------------------------------------------------------- plan
def _sanitise_plan(plan: SearchPlan, state: ScoutState) -> SearchPlan:
    req = state["request"]
    if req.country_code and plan.country_code != req.country_code:
        plan.country_code = req.country_code
    plan.target_postings = max(10, min(plan.target_postings, config.MAX_TARGET_POSTINGS))
    return plan


def plan_search(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    req = state["request"]
    plan, warn = call_structured(get_llm(runtime), SearchPlan, PLAN_SYSTEM, PLAN_HUMAN,
                                 {"request": req.model_dump(), "assumptions": state.get("assumptions", [])},
                                 lambda: heuristics.search_plan(req), "plan_search")
    return {"search_plan": _sanitise_plan(plan, state), "warnings": [warn] if warn else []}


def approve_plan(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    """Optional second pause: the user approves or edits the plan before any API call.
    Enabled per run with ``ScoutContext.require_plan_approval``; otherwise a pass-through."""
    if not ctx(runtime).require_plan_approval:
        return {}
    plan = state["search_plan"]
    decision = interrupt({"type": "plan_approval", "plan": plan.model_dump(),
                          "hint": "Resume with {'approved': true} or {'approved': true, 'edits': {field: value}}."})
    edits = {}
    if isinstance(decision, dict):
        edits = decision.get("edits") or {k: v for k, v in decision.items() if k in SearchPlan.model_fields}
    if not edits:
        return {"plan_review": "Plan approved by the user without changes."}
    try:
        new_plan = SearchPlan.model_validate({**plan.model_dump(), **edits})
    except Exception as e:  # noqa: BLE001
        return {"plan_review": "User edits were invalid; kept the original plan.",
                "warnings": [f"Plan edits rejected ({type(e).__name__}); used the original plan."]}
    return {"search_plan": new_plan, "plan_review": f"User edited the plan: {', '.join(sorted(edits))}."}


# ---------------------------------------------------------------- fetch
def _attempt_key(what: str, where: str, max_days_old: int, page: int) -> tuple:
    return (what.lower().strip(), (where or "").lower().strip(), int(max_days_old), int(page))


def fetch_postings(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    """The model decides which ``search_jobs`` calls to make (bind_tools); this node executes
    them, logs every call, enforces a call budget and dedupes the results."""
    plan = state["search_plan"]
    round_no = state.get("retry_count", 0)
    jobs = get_jobs(runtime)
    tool = make_search_jobs_tool(jobs)
    model = get_llm(runtime).with_tools([tool])
    prior = state.get("search_attempts", [])
    done = {_attempt_key(a.what, a.where, a.max_days_old, a.page) for a in prior if not a.error}
    collected = {p.id: p for p in state.get("postings", [])}
    payload = {"plan": plan.model_dump(), "round": round_no, "already_have": len(collected),
               "already_searched": [list(k) for k in sorted(done)]}
    convo = [SystemMessage(FETCH_SYSTEM), HumanMessage(with_input(FETCH_HUMAN, payload))]
    new_msgs, attempts, warnings = [], [], []
    raw_count, calls = 0, 0

    def prepare(args: dict) -> tuple[dict, Optional[str]]:
        """Normalise the model's arguments; return a skip reason instead of calling when needed."""
        nonlocal calls
        args = {"what": str(args.get("what") or plan.title_variants[0]),
                "where": plan.location if args.get("where") is None else str(args.get("where")),
                "country": str(args.get("country") or plan.country_code).lower(),
                "max_days_old": int(args.get("max_days_old") or plan.max_days_old),
                "page": max(1, int(args.get("page") or 1))}
        key = _attempt_key(args["what"], args["where"], args["max_days_old"], args["page"])
        if any(a.fatal for a in attempts):
            return args, "Skipped: the jobs API reported a fatal error."
        if breaker["open"]:
            return args, "Skipped: the jobs API keeps failing; stopped calling it for this round."
        if key in done:
            return args, "Already searched; skipped."
        if calls >= config.MAX_TOOL_CALLS_PER_FETCH:
            return args, "Call budget exhausted; stop searching."
        calls += 1
        done.add(key)
        return args, None

    def record(args: dict, msg) -> ToolMessage:
        nonlocal raw_count
        res = msg.artifact
        attempts.append(SearchAttempt(round=round_no, what=args["what"], where=args["where"], country=args["country"],
                                      max_days_old=args["max_days_old"], page=args["page"], results=len(res.postings),
                                      total_available=res.total_available, error=res.error, fatal=res.fatal))
        breaker["fails"] = breaker["fails"] + 1 if res.error else 0
        if breaker["fails"] >= config.MAX_CONSECUTIVE_API_FAILURES:
            breaker["open"] = True
        raw_count += len(res.postings)
        for p in res.postings:
            collected.setdefault(p.id, p)
        return ToolMessage(msg.content, tool_call_id=msg.tool_call_id, name="search_jobs")  # no artifact in state

    def run_calls(requested: list[tuple[str, dict]]) -> list[ToolMessage]:
        """Execute one turn's tool calls concurrently (Adzuna latency dominates run time)."""
        call = lambda cid, args: tool.invoke({"type": "tool_call", "id": cid, "name": "search_jobs", "args": args})  # noqa: E731
        results: dict[str, ToolMessage] = {}
        prepared = []
        if requested and not any(not a.error for a in [*prior, *attempts]):
            # nothing has succeeded yet: probe with one call first, so bad keys or a dead API cost one request
            cid, args = requested[0]
            args, skip = prepare(args)
            results[cid] = ToolMessage(skip, tool_call_id=cid, name="search_jobs") if skip else record(args, call(cid, args))
            requested = requested[1:]
        prepared = [(cid, *prepare(args)) for cid, args in requested]
        todo = [(cid, args) for cid, args, skip in prepared if skip is None]
        with ThreadPoolExecutor(max_workers=config.ADZUNA_PARALLEL_CALLS) as pool:
            futures = {cid: pool.submit(call, cid, args) for cid, args in todo}
        for cid, args, skip in prepared:
            results[cid] = ToolMessage(skip, tool_call_id=cid, name="search_jobs") if skip else record(args, futures[cid].result())
        return list(results.values())

    breaker = {"fails": 0, "open": False}
    made_calls = False
    for _ in range(config.MAX_TOOL_ROUNDS):
        try:
            ai = model.invoke(convo)
        except Exception as e:  # noqa: BLE001
            warnings.append(f"fetch_postings: tool-calling model failed ({type(e).__name__}); used the plan directly.")
            log.warning("tool-calling model failed: %s", e)
            break
        if not isinstance(ai, AIMessage):
            break
        convo.append(ai)
        new_msgs.append(ai)
        if not ai.tool_calls:
            break
        made_calls = True
        tms = run_calls([(tc.get("id") or f"call_{len(attempts)}_{i}", tc.get("args", {})) for i, tc in enumerate(ai.tool_calls)])
        convo.extend(tms)
        new_msgs.extend(tms)
        if any(a.fatal for a in attempts) or breaker["open"]:
            break
        if len(collected) >= plan.target_postings or calls >= config.MAX_TOOL_CALLS_PER_FETCH:
            break

    if not made_calls:
        # deterministic fallback: page 1 of every planned variant
        if not warnings:
            warnings.append("fetch_postings: model made no tool calls; executed the search plan directly.")
        run_calls([(f"fallback_{round_no}_{i}", {"what": v, "page": 1}) for i, v in enumerate(plan.title_variants)])
    if breaker["open"]:
        warnings.append(f"Jobs API failed {config.MAX_CONSECUTIVE_API_FAILURES} times in a row; stopped searching this round.")

    for a in attempts:
        if a.error:
            warnings.append(f"Jobs API error for '{a.what}' in '{a.where or a.country}' (page {a.page}): {a.error}")
    postings, dupes = dedupe(collected.values())
    return {"messages": new_msgs, "search_attempts": attempts, "postings": postings,
            "raw_fetched": state.get("raw_fetched", 0) + raw_count, "warnings": warnings}


# ---------------------------------------------------------------- coverage & routing
def assess_coverage(state: ScoutState) -> dict:
    plan, req = state["search_plan"], state["request"]
    postings = state.get("postings", [])
    relevant = [p for p in postings if is_relevant(p.title, req.role, plan.title_variants)]
    needed = min(config.MIN_RELEVANT_POSTINGS, plan.target_postings)
    attempts = state.get("search_attempts", [])
    fatal = next((a.error for a in attempts if a.fatal), None)
    latest = [a for a in attempts if a.round == state.get("retry_count", 0)]
    if not fatal and latest and all(a.error for a in latest):
        # every call this round failed: the API is down, broadening would only add more failing calls
        fatal = f"Jobs API unavailable: {latest[-1].error}"
    return {"relevant_postings": relevant,
            "coverage": {"relevant": len(relevant), "deduped": len(postings), "target": plan.target_postings,
                         "min_required": needed, "enough": len(relevant) >= needed, "fatal_error": fatal}}


def route_after_coverage(state: ScoutState) -> Union[str, list[Send]]:
    """Decision 2: too few relevant postings and retries left -> broaden_search.
    Otherwise analyse: fan out one ``extract_skills`` task per batch with ``Send``
    (or go straight to ``analyse`` when there is nothing to analyse)."""
    cov = state["coverage"]
    if not cov["enough"] and state.get("retry_count", 0) < config.MAX_BROADEN_RETRIES and not cov["fatal_error"]:
        return "broaden_search"
    relevant = state.get("relevant_postings", [])
    if not relevant:
        return "analyse"
    size = config.SKILL_BATCH_SIZE
    return [Send("extract_skills", {"batch_index": i // size, "postings": relevant[i:i + size], "role": state["request"].role})
            for i in range(0, len(relevant), size)]


# ---------------------------------------------------------------- broaden
def broaden_search(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    """Retry 1: add title synonyms and double the date window.
    Retry 2: widen the location (city -> region -> country) and extend the window to 120 days."""
    plan, req = state["search_plan"], state["request"]
    retry = state.get("retry_count", 0) + 1
    found = state["coverage"]["relevant"]
    suggestion, warn = call_structured(
        get_llm(runtime), BroadenPlan, BROADEN_SYSTEM, BROADEN_HUMAN,
        {"request": req.model_dump(), "plan": plan.model_dump(), "relevant_found": found, "retry": retry},
        lambda: heuristics.broaden_plan(plan, req, retry), "broaden_search")
    new = plan.model_copy(deep=True)
    changes = []
    if retry == 1:
        extra = [v for v in suggestion.extra_title_variants if v.lower() not in {t.lower() for t in new.title_variants}]
        if extra:
            new.title_variants = (new.title_variants + extra)[:8]
            changes.append(f"added titles {extra}")
        new.max_days_old = min(180, max(60, new.max_days_old * 2))
        changes.append(f"date window {plan.max_days_old} -> {new.max_days_old} days")
    else:
        wider = suggestion.wider_location.strip()
        if wider.lower() == new.location.lower():
            wider = ""
        if new.location:
            changes.append(f"location '{new.location}' -> '{wider or 'whole country'}'")
            new.location = wider
        new.max_days_old = max(new.max_days_old, 120)
        changes.append(f"date window -> {new.max_days_old} days")
        extra = [v for v in suggestion.extra_title_variants if v.lower() not in {t.lower() for t in new.title_variants}]
        if extra:
            new.title_variants = (new.title_variants + extra)[:8]
            changes.append(f"added titles {extra}")
    note = f"Only {found} relevant postings found; broadening (retry {retry}/{config.MAX_BROADEN_RETRIES}): {'; '.join(changes)}."
    out = {"search_plan": new, "retry_count": retry, "warnings": [note] + ([warn] if warn else [])}
    if retry == 2 and plan.location and new.location != plan.location:
        out["assumptions"] = [f"Widened the search area from {plan.location} to {new.location or 'the whole country'} to find enough postings."]
    return out
