# Talent Market Scout Agent: write-up

**Repo:** <https://github.com/Rajat6110/Talent-market-scout-agent> ·
**Live app:** <https://talent-market-scout-1he9.onrender.com>

## What it does

A recruiter types a hiring request such as *"Data Analyst, Bangalore"*. The agent works out what is
being asked, asks a question or two if the request is unclear, searches real job postings on Adzuna,
and returns a **talent market brief** as JSON and Markdown. The brief answers four questions a
recruiter cares about:

- **How many jobs are open, and from how many employers?**
- **What do they pay?** A salary band built from employer-stated pay, with estimates kept separate.
- **Which skills do employers ask for?** Each skill is counted once per posting, and variants such
  as "PowerBI" and "Power BI" are merged.
- **How hard will the role be to fill?** A hiring outlook of Favourable, Competitive or Hard to fill.

Every insight carries a confidence tag, a plain-English "what this means", and the ids and URLs of
the postings behind it, so any figure can be checked against its source.

## Architecture

The agent is a LangGraph `StateGraph` over one typed `ScoutState`, with 11 single-purpose nodes:

```
intake → check_clarity ─(unclear)→ clarify [pause] → check_clarity
                       └(clear)→ plan_search → approve_plan [optional pause] → fetch_postings
fetch_postings → assess_coverage ─(too few, max 2×)→ broaden_search → fetch_postings
                                 └(enough)→ extract_skills (Send batches of 100) → analyse → write_brief
```

The design rule is **the LLM handles judgement and Python handles numbers.**

- **The model's jobs:** it decides whether a request is clear, which job titles to search, which
  tool calls to make, which skills a posting names, and how to word the brief.
- **Code's jobs:** it computes every count, median, percentile, confidence tag and the hiring
  outlook. `analytics.py` turns the postings into *facts*.
- **How the two meet:** the brief-writing call must cite a fact for each insight. A validator
  rejects any number that does not appear in the cited fact. The model gets one retry, and after
  that code writes the sentence itself.

I chose this split because an LLM that writes numbers will eventually invent one, and the brief is
only useful if every figure can be traced to real postings.

The other parts:

- **Searching.** `search_jobs` is a LangChain `@tool` bound to the model with `bind_tools`. The model
  chooses the queries, and the node runs them in parallel within a call budget.
- **Model output.** Every LLM call uses `with_structured_output` with a Pydantic schema.
- **Providers.** The agent works with Gemini, Anthropic or OpenAI, and each has a fallback model.
- **Interfaces.** It runs from a CLI and from a FastAPI web app. On the deployed page, visitors can
  paste their own keys. The keys stay in memory for that one run.

## Human-in-the-loop

The pause has three parts:

1. **Pause.** `check_clarity` judges the request, and `route_after_clarity` sends an unclear one to
   `clarify`. That node calls `interrupt()` with 1 to 3 questions, each with a reason and suggested
   answers.
2. **Save.** `MemorySaver` checkpoints the run under its `thread_id`.
3. **Resume.** The CLI or web page shows the questions, then calls `Command(resume=answers)` on the
   same thread. `clarify` has no LLM call and no side effect, so it is safe to re-run on resume.

The answers are then merged into the request: "Engineer" plus "Software" becomes "Software Engineer".
A vague answer gets one follow-up question. After two rounds, the agent goes ahead with defaults and
lists them as assumptions in the brief.

Two optional extras build on this:

- **Approve the search plan.** A second pause lets the user approve or edit the search plan before
  any API call is made.
- **Memory.** A LangGraph Store remembers each user's chosen currency and default country across
  runs. The web page shows what it remembers and has a button to forget it.

## How it meets the assessment

| Asked for | Delivered |
|---|---|
| `StateGraph` with typed state | `graph.py`, `state.py` |
| Clarifying pause with `interrupt()` and `Command(resume)` | `clarify` node; resumes on the same thread |
| Checkpointer | `MemorySaver` |
| Conditional edges | `route_after_clarity`, `route_after_coverage` |
| Jobs API as a LangChain tool | `search_jobs` `@tool` with `bind_tools` |
| Structured output with Pydantic | Every LLM call; `MarketBrief` schema |
| Broaden at most twice, then say so | `broaden_search`; the brief's run notes record it |
| Batching above 200 postings | `Send` fan-out, 100 postings per batch |
| Skills counted once, variants merged | Alias map in `skills.py` |
| JSON and Markdown brief | `brief.json`, `brief.md` |
| Edge cases: large, niche, vague, messy pay, API errors | Each one has its own tests |
| *Good to have:* UI, plan approval, `Send`, retries and fallback, deployment | All done; live on Render |
| *Stretch:* long-term memory with a Store | Done |

**Evidence that it works**

- **Tests:** 78 pytest tests pass with every API mocked.
- **Varied inputs:** a rehearsal script runs 15 different requests, and all 15 finish.
- **Sample runs:** `samples/` has a clear run and an ambiguous run, plus five more. Each run covers
  one path through the graph.

## Failure modes

These are known limitations, stated honestly:

- **Skills are undercounted.** Adzuna returns about 500 characters of each ad, so skills mentioned
  later in an ad are missed.
- **Pay often rests on estimates.** Many Adzuna salaries are predicted rather than stated by the
  employer. They are kept separate. With fewer than five stated salaries, the band uses labelled
  estimates or is left out.
- **The relevance filter matches words.** It can drop real matches that have unusual titles.
- **The outlook measures demand only.** There is no candidate-supply data, so a busy city can read
  "Hard to fill" even when talent is plentiful.
- **Broadening changes the question.** "Actuary, Kochi" can widen to all of India. The brief says
  so, but its figures then describe the wider market.
- **Slow or busy LLMs.** Free-tier models can be slow or overloaded. These protections keep a run
  from hanging:
  - each call is capped at 30 seconds;
  - only malformed output is retried;
  - when the model is overloaded, the agent waits briefly and then moves to backup models;
  - a model that fails is skipped for the rest of the run.

  If every model fails, a rule-based fallback takes over, and the run notes say so.

## What's next

- **Better skill coverage:** take full job descriptions from a second source whose terms allow it.
- **Trends:** daily snapshots to show how fast postings appear and how pay changes over time.
- **Pauses that survive a restart:** a Postgres checkpointer and store.
- **An evaluation set:** a set of reference briefs to score number traceability and question quality.
- **A real hiring outlook:** add a candidate-supply signal, so the outlook compares demand against
  supply.
