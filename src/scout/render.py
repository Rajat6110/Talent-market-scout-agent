"""MarketBrief (JSON) -> client-ready Markdown."""

from __future__ import annotations

from .schemas import MarketBrief

_BADGE = {"High": "🟢 High", "Medium": "🟡 Medium", "Low": "🔴 Low"}


def _money(v: float, cur: str) -> str:
    return f"{cur} {v:,.0f}"


def render_markdown(b: MarketBrief, max_ids: int = 5) -> str:
    r, rec, o, n = b.request, b.recommendations, b.hiring_outlook, b.run_notes
    extras = ", ".join(x for x in [r.seniority, r.work_mode, r.currency] if x)
    L = [f"# Talent market brief: {r.role} — {r.location or 'whole country'}", "",
         f"_Generated {b.generated_at} · {n.postings_analysed} postings analysed"
         + (f" · {extras}" if extras else "") + "_", "",
         "## Summary", "", b.summary, "",
         f"## Hiring outlook: **{o.rating}**", "", o.reason, "",
         f"<sub>Rule-based pressure score {o.score}/100 ({o.signals.get('rule', '')}).</sub>", "",
         "## Key insights", "", "| # | Insight | Dimension | Confidence | Postings | Evidence (Adzuna ids) |",
         "|---|---|---|---|---|---|"]
    for i, ins in enumerate(b.insights, 1):
        ids = ", ".join(ins.evidence_ids[:max_ids]) + (f" +{len(ins.evidence_ids) - max_ids} more" if len(ins.evidence_ids) > max_ids else "")
        text = ins.text.replace('|', '/') + (f"<br>_What this means: {ins.meaning.replace('|', '/')}_" if ins.meaning else "")
        L.append(f"| {i} | {text} | {ins.dimension} | {_BADGE[ins.confidence]} | {ins.posting_count} | {ids or '-'} |")
    L += ["", "## Recommendations", "", f"- **Job title to advertise:** {rec.job_title}"]
    if rec.salary_band:
        sb = rec.salary_band
        L.append(f"- **Salary band:** {_money(sb.min, sb.currency)} – {_money(sb.max, sb.currency)} per year "
                 f"({'employer-disclosed' if sb.basis == 'disclosed' else 'Adzuna estimates'}, n={sb.sample_size})")
    else:
        L.append("- **Salary band:** not recommended")
    if rec.salary_note:
        L.append(f"  - {rec.salary_note}")
    L.append(f"- **Lead the job description with:** {', '.join(rec.top_skills) if rec.top_skills else 'insufficient skill data'}")
    L += ["", "## Run notes", ""]
    if n.questions_and_answers:
        L.append("**Clarifying questions**")
        L += [f"- Q: {qa.question}  \n  A: {qa.answer}" for qa in n.questions_and_answers]
    else:
        L.append("**Clarifying questions:** none asked (request was clear).")
    if n.plan_review:
        L.append(f"\n**Search plan review:** {n.plan_review}")
    L += ["", f"- Postings fetched (raw): {n.postings_fetched}; after dedupe: {n.postings_after_dedupe}; "
              f"relevant and analysed: {n.postings_analysed}",
          f"- Broadening retries used: {n.retries_used} of 2; skill-extraction batches: {n.batches}",
          f"- Data source: {n.data_source}"]
    if n.assumptions:
        L += ["", "**Assumptions**"] + [f"- {a}" for a in n.assumptions]
    if n.warnings:
        L += ["", "**Warnings**"] + [f"- {w}" for w in n.warnings]
    if n.search_attempts:
        L += ["", "<details><summary>Search attempts</summary>", "", "| Round | What | Where | Country | Days | Page | Results | Error |",
              "|---|---|---|---|---|---|---|---|"]
        L += [f"| {a.round} | {a.what} | {a.where or '(country)'} | {a.country} | {a.max_days_old} | {a.page} | {a.results} | {a.error or ''} |"
              for a in n.search_attempts]
        L += ["", "</details>"]
    if b.sources:
        L += ["", "## Source postings (top 10)", "", "| Id | Title | Company | Location | Posted | Salary |", "|---|---|---|---|---|---|"]
        for s in b.sources:
            title = f"[{s.title}]({s.url})" if s.url else s.title
            L.append(f"| {s.id} | {title} | {s.company} | {s.location} | {s.created or ''} | {s.salary or 'not stated'} |")
    L.append("")
    return "\n".join(L)
