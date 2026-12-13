"""extract_skills (one parallel task per batch, via Send) and analyse (pure Python stats)."""

from __future__ import annotations

from datetime import datetime, timezone

from langgraph.runtime import Runtime

from .. import config, heuristics
from ..analytics import build_facts, compute_stats
from ..config import ScoutContext
from ..prompts import SKILLS_HUMAN, SKILLS_SYSTEM
from ..schemas import ADZUNA_COUNTRIES, PostingSkills, SkillBatch
from ..state import ScoutState
from .common import call_structured, get_llm


def extract_skills(task: dict, runtime: Runtime[ScoutContext]) -> dict:
    """LLM skill extraction for one batch. Input is the ``Send`` payload, not the full state."""
    postings = task["postings"]
    rows = [{"id": p.id, "title": p.title, "description": p.description} for p in postings]
    batch, warn = call_structured(get_llm(runtime), SkillBatch, SKILLS_SYSTEM, SKILLS_HUMAN,
                                  {"role": task.get("role", ""), "postings": rows},
                                  lambda: heuristics.skills_for(rows), f"extract_skills[batch {task['batch_index']}]")
    valid = {r["id"] for r in rows}
    by_id = {r.posting_id: r for r in batch.results if r.posting_id in valid}
    missing = [r for r in rows if r["id"] not in by_id]
    if missing:  # model skipped some postings: fill them deterministically
        for ps in heuristics.skills_for(missing).results:
            by_id[ps.posting_id] = ps
    results = [PostingSkills(posting_id=i, skills=by_id[i].skills) for i in [r["id"] for r in rows]]
    return {"skill_results": results, "batches": [task["batch_index"]], "warnings": [warn] if warn else []}


def analyse(state: ScoutState) -> dict:
    """Compute every number the brief may use. No LLM here."""
    req, plan = state["request"], state["search_plan"]
    relevant = state.get("relevant_postings", [])
    currency = (req.currency or ADZUNA_COUNTRIES.get(plan.country_code, "USD")).upper()
    assumptions = []
    if not req.currency:
        assumptions.append(f"Pay reported as annual {currency} (the currency Adzuna uses for this country).")
    stats = compute_stats(relevant, state.get("skill_results", []), currency, now=datetime.now(timezone.utc),
                          batches=len(state.get("batches", [])))
    if stats.salary.fx_note:
        assumptions.append(stats.salary.fx_note)
    norm = {p: c for p, c in stats.salary.periods_detected.items() if p != "annual"}
    if norm:
        assumptions.append("Normalised non-annual pay to annual: " + ", ".join(f"{c} {p}" for p, c in norm.items())
                           + f" (hourly x{config.HOURS_PER_YEAR}, daily x{config.DAYS_PER_YEAR}, monthly x{config.MONTHS_PER_YEAR}).")
    warnings = []
    n = len(relevant)
    if n > config.LARGE_SAMPLE_THRESHOLD:
        warnings.append(f"Large sample: analysed {n} postings in {stats.batches} skill-extraction batches.")
    retries = state.get("retry_count", 0)
    if 0 < n < config.MIN_RELEVANT_POSTINGS:
        warnings.append(f"Thin evidence: only {n} relevant postings found after {retries} broadening round(s).")
    if n == 0:
        warnings.append(f"No relevant postings found after {retries} broadening round(s); brief contains no market figures.")
    location = plan.location or req.location
    facts = build_facts(stats, req.role, location, plan.max_days_old, retries)
    return {"stats": stats, "facts": facts, "assumptions": assumptions, "warnings": warnings}
