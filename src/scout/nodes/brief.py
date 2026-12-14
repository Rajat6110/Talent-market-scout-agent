"""write_brief: the LLM writes the wording; code owns every number, tag and id."""

from __future__ import annotations

import re

from langchain_core.messages import HumanMessage
from langgraph.runtime import Runtime

from .. import heuristics
from ..analytics import fmt_money, hiring_outlook, posting_annual_salary, salary_band
from ..config import ScoutContext
from ..prompts import BRIEF_HUMAN, BRIEF_RETRY, BRIEF_SYSTEM
from ..render import render_markdown
from ..schemas import (QA, BriefDraft, Fact, HiringOutlook, Insight, MarketBrief, Recommendation, RunNotes,
                       SkillShare, SourcePosting)
from ..state import ScoutState
from .common import call_structured, ctx, get_jobs, get_llm
from .intake import PREFS_NS

_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set[float]:
    out = set()
    for m in _NUM.findall(text or ""):
        try:
            out.add(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _allowed(nums: set[float], allowed: set[float]) -> set[float]:
    """Numbers not backed by the input (small counting words like 'top 3' are allowed)."""
    return {n for n in nums if n not in allowed and not (n <= 10 and n == int(n))}


def validate_draft(draft: BriefDraft, facts: list[Fact], outlook: HiringOutlook) -> list[str]:
    by_id = {f.fact_id: f for f in facts}
    all_nums = set().union(*(numbers_in(f.statement) for f in facts)) if facts else set()
    all_nums |= numbers_in(outlook.reason) | {float(v) for v in outlook.signals.values() if isinstance(v, (int, float))}
    all_nums |= {round(float(v) * 100) for v in outlook.signals.values() if isinstance(v, float) and v <= 1}
    errors = []
    for ins in draft.insights:
        f = by_id.get(ins.fact_id)
        if f is None:
            if facts:
                errors.append(f"insight cites unknown fact_id '{ins.fact_id}'")
            continue
        bad = _allowed(numbers_in(ins.text), numbers_in(f.statement))
        if bad:
            errors.append(f"insight for {ins.fact_id} uses numbers not in that fact: {sorted(bad)}")
    bad = _allowed(numbers_in(draft.summary), all_nums)
    if bad:
        errors.append(f"summary uses numbers not in the facts: {sorted(bad)}")
    bad = _allowed(numbers_in(draft.outlook_reason), all_nums)
    if bad:
        errors.append(f"outlook_reason uses numbers not in the signals: {sorted(bad)}")
    return errors


def _sources(state: ScoutState, currency: str) -> list[SourcePosting]:
    posts = list(state.get("relevant_postings", []))
    posts.sort(key=lambda p: (not (p.has_salary and not p.salary_is_predicted), -(p.created.timestamp() if p.created else 0)))
    out = []
    for p in posts[:10]:
        sal = None
        if p.has_salary:
            res = posting_annual_salary(p, currency)
            raw = f"{p.salary_min or p.salary_max:,.0f}-{p.salary_max or p.salary_min:,.0f}"
            sal = f"{raw} ({'Adzuna estimate' if p.salary_is_predicted else 'disclosed'}" + \
                  (f"; ~{fmt_money(res[0], currency)}/yr, {res[1]}" if res else "") + ")"
        out.append(SourcePosting(id=p.id, title=p.title, company=p.company, location=p.location,
                                 created=p.created.date().isoformat() if p.created else None, salary=sal, url=p.redirect_url))
    return out


def write_brief(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    req, plan = state["request"], state["search_plan"]
    stats = state.get("stats")
    facts: list[Fact] = state.get("facts", [])
    cov = state.get("coverage", {})
    retries = state.get("retry_count", 0)
    outlook = hiring_outlook(stats, len(state.get("relevant_postings", [])), retries, cov.get("fatal_error"))
    top_titles = [t.name for t in stats.demand.top_titles] if stats else []
    warnings: list[str] = []

    payload = {"request": req.model_dump(), "facts": [f.model_dump() for f in facts], "outlook": outlook.model_dump(),
               "top_titles": top_titles, "assumptions": state.get("assumptions", []),
               "postings_analysed": len(state.get("relevant_postings", [])), "retries_used": retries}
    fallback = lambda: heuristics.brief_draft(facts, outlook, top_titles, req)  # noqa: E731
    llm = get_llm(runtime)
    draft, warn = call_structured(llm, BriefDraft, BRIEF_SYSTEM, BRIEF_HUMAN, payload, fallback, "write_brief")
    errors = validate_draft(draft, facts, outlook) if not warn else []
    if errors:  # one corrective retry with the validation errors, then per-field repair
        retry_msg = HumanMessage(BRIEF_RETRY.format(errors="; ".join(errors)))
        draft2, warn2 = call_structured(llm, BriefDraft, BRIEF_SYSTEM, BRIEF_HUMAN, payload, fallback, "write_brief retry",
                                        extra_messages=[retry_msg])
        errors2 = validate_draft(draft2, facts, outlook)
        draft = draft2
        if errors2:
            safe = fallback()
            by_id = {f.fact_id: f for f in facts}
            fixed = []
            for ins in draft.insights:
                f = by_id.get(ins.fact_id)
                if f and not _allowed(numbers_in(ins.text), numbers_in(f.statement)):
                    fixed.append(ins)
                elif f:
                    fixed.append(ins.model_copy(update={"text": f.statement}))
            draft = draft.model_copy(update={"insights": fixed or safe.insights})
            if any("summary" in e for e in errors2):
                draft.summary = safe.summary
            if any("outlook_reason" in e for e in errors2):
                draft.outlook_reason = safe.outlook_reason
            warnings.append("write_brief: draft cited unsupported numbers twice; replaced those parts with computed statements.")
    if warn:
        warnings.append(warn)

    # assemble: confidence, counts and evidence come from the facts, never from the LLM
    by_id = {f.fact_id: f for f in facts}
    insights, seen = [], set()
    for ins in draft.insights:
        f = by_id.get(ins.fact_id)
        if f is None or f.fact_id in seen:
            continue
        seen.add(f.fact_id)
        insights.append(Insight(text=ins.text, dimension=f.dimension, confidence=f.confidence,
                                posting_count=f.posting_count, evidence_ids=f.evidence_ids, meaning=f.meaning,
                                headline=f.headline))
    if not insights:
        insights = [Insight(text=f"No relevant postings were found for {req.role} in {req.location or 'the requested area'}; "
                                 f"there is no evidence to base market insights on.", dimension="demand", confidence="Low",
                            posting_count=0, evidence_ids=[])]
    band, band_note = salary_band(stats) if stats and stats.demand.postings_analysed else (None, "Insufficient pay data: no postings.")
    title = draft.recommended_job_title.strip()
    if top_titles and title.lower() not in {t.lower() for t in top_titles} and req.role.lower() not in title.lower():
        title = top_titles[0]
    top_skills = [s.name for s in stats.skills.top_skills[:5]] if stats else []
    skill_shares = [SkillShare(name=s.name, count=s.count, share=s.share) for s in stats.skills.top_skills[:5]] if stats else []
    if band is not None and stats:
        band = band.model_copy(update={"median": stats.salary.median if band.basis == "disclosed" else stats.salary.predicted_median})
    outlook = outlook.model_copy(update={"reason": draft.outlook_reason.strip() or outlook.reason})

    jobs = get_jobs(runtime)
    attempts = state.get("search_attempts", [])
    notes = RunNotes(
        questions_and_answers=[QA(question=x["question"], answer=x["answer"] or "(no answer)") for x in state.get("clarification_log", [])],
        plan_review=state.get("plan_review"),
        postings_fetched=state.get("raw_fetched", 0),
        postings_after_dedupe=len(state.get("postings", [])),
        postings_analysed=len(state.get("relevant_postings", [])),
        distinct_employers=stats.demand.distinct_employers if stats else 0,
        days_searched=state["search_plan"].max_days_old if state.get("search_plan") else 0,
        search_attempts=attempts,
        retries_used=retries,
        batches=stats.batches if stats else 0,
        assumptions=list(dict.fromkeys(state.get("assumptions", []))),
        warnings=list(dict.fromkeys(state.get("warnings", []) + warnings)),
        data_source=f"{getattr(jobs, 'source_name', 'adzuna')}; LLM: {getattr(llm, 'name', 'unknown')}",
    )
    brief = MarketBrief(request=req, summary=draft.summary.strip(), insights=insights,
                        recommendations=Recommendation(job_title=title or req.role, salary_band=band, salary_note=band_note,
                                                       top_skills=top_skills, skill_shares=skill_shares),
                        hiring_outlook=outlook, run_notes=notes,
                        sources=_sources(state, stats.salary.currency if stats else (req.currency or "USD")))

    store = getattr(runtime, "store", None)
    if store is not None:  # long-term memory: remember currency and default country per user
        # only explicit choices are remembered, never values the agent inferred
        key = (PREFS_NS, ctx(runtime).user_id)
        prefs = dict(item.value) if (item := store.get(key, "defaults")) else {}
        if state.get("currency_explicit") and req.currency:
            prefs["currency"] = req.currency
        if req.country_code:
            prefs["country_code"] = req.country_code
        store.put(key, "defaults", prefs)
    return {"brief": brief, "brief_markdown": render_markdown(brief), "warnings": warnings}
