# Demo walkthrough script (2-3 minutes)

A plan for the screen recording. Times are cumulative.

**0:00 – The problem (15 s).** A CSM gets "how hard is this role to hire, what should we pay, which
skills should the ad lead with?" This agent answers that with a brief where every number traces back to
real Adzuna postings.

**0:15 – The graph (40 s).** Open `src/scout/graph.py` and the Mermaid graph in the README.
- 11 nodes, typed `ScoutState` (`state.py`): each field says which node writes it.
- Two routing functions on conditional edges: `route_after_clarity` (clarify or skip) and
  `route_after_coverage` (broaden, at most twice, or analyse).
- `Send` fans skill extraction out in batches; a reducer merges the results.

**0:55 – Live run with a pause (50 s).** In the web app (or `python cli.py "Engineer, Texas"`):
- The agent pauses with questions. Point at `clarify` calling `interrupt()`.
- Answer "Software" and "All of Texas". Explain `Command(resume=...)` on the same `thread_id`, restored
  by `MemorySaver`.
- Show the progress list: plan, tool calls, coverage check, batches, brief.

**1:45 – The brief (30 s).** The hiring outlook and its scale; open roles, typical pay and the title to
advertise; the skill bars; "What we found" (headline, advice, evidence, confidence tag, "Show the postings
behind this"); then Run notes (questions, search attempts, assumptions).

**2:15 – Key decisions (30 s).**
- LLM for judgement, Python for numbers. Open `nodes/brief.py::validate_draft`: a number that is not in
  the computed facts is rejected.
- Tool calling: `tools.py`, the model chooses the queries; the node enforces a budget and dedupes.
- Failures: retries, fallback model, rule-based fallback, circuit breaker. `pytest -q` runs 78 tests
  without keys.

**2:45 – Honest limits (15 s).** Truncated descriptions undercount skills, many salaries are
estimates, and the outlook uses demand signals only.

## Before the live interview

They will give a role and location on the spot. Check beforehand:

```bash
python scripts/adzuna_smoke.py                       # Adzuna key works
python cli.py "Data Analyst, Bangalore" --provider gemini   # LLM key works, full run
```

If the request names a city Adzuna does not cover, the agent will ask for a country. If a free-tier LLM
hits its rate limit, the run still finishes on the rule-based fallback and the red notice says so.
