# Talent Market Scout Agent

A human-in-the-loop **LangGraph** agent that turns a hiring request ("Data Analyst, Bangalore") into an
evidence-backed talent market brief: how many jobs are open, what they pay, which skills employers want,
and how hard the role will be to fill. It asks clarifying questions when the request is vague, fetches
real postings from the **Adzuna** jobs API through tool calling, computes every number in Python, and
writes the brief as JSON and Markdown. Each insight lists the posting ids behind it.

**Design rule: the LLM handles judgement, Python handles numbers.** The model decides whether a request
is clear, which titles to search, which skills a posting mentions, and how to word the brief. Code
computes counts, medians, percentiles, confidence tags and the hiring outlook, so every figure can be
reproduced from the saved postings.

## The graph

```mermaid
flowchart TD
    S([start]) --> intake
    intake --> check_clarity
    check_clarity -- "route_after_clarity: unclear" --> clarify
    clarify["clarify ⏸ interrupt()"] -- "answers (max 2 rounds)" --> check_clarity
    check_clarity -- "clear / rounds used" --> plan_search
    plan_search --> approve_plan["approve_plan ⏸ optional"]
    approve_plan --> fetch_postings["fetch_postings (LLM + search_jobs tool)"]
    fetch_postings --> assess_coverage
    assess_coverage -- "route_after_coverage: too few, retries left" --> broaden_search
    broaden_search -- "max 2 times" --> fetch_postings
    assess_coverage -- "enough / retries used: Send × K batches" --> extract_skills
    assess_coverage -- "zero postings" --> analyse
    extract_skills --> analyse["analyse (pure Python)"]
    analyse --> write_brief
    write_brief --> E([end])
```

| Node | Does | LLM? |
|---|---|---|
| `intake` | Parses free text (or a dict) into a `HiringRequest`; applies remembered preferences from the Store | yes (parse) |
| `check_clarity` | Classifies the request → `ClarityCheck {is_clear, questions[1-3], refined_request, assumptions}` | yes |
| `clarify` | **Pause.** `interrupt({questions, why, options})`; no LLM calls or side effects, so re-running it on resume is safe | no |
| `plan_search` | `SearchPlan {title_variants, location, country_code, max_days_old, target_postings}` | yes |
| `approve_plan` | Optional second pause: approve or edit the plan before any API call | no |
| `fetch_postings` | Model with `bind_tools([search_jobs])` decides the calls; the node executes them under a call budget, logs each one, dedupes | yes (tool calling) |
| `assess_coverage` | Title-relevance filter and coverage verdict | no |
| `broaden_search` | Retry 1: more title synonyms and a longer date window. Retry 2: wider area (city → region → country) | yes (suggestions) |
| `extract_skills` | One parallel task per batch of 40 postings via `Send`; results merged with an `operator.add` reducer | yes |
| `analyse` | Demand, pay and skill statistics plus evidence-backed facts with confidence tags | no |
| `write_brief` | LLM writes wording (`BriefDraft`); code attaches counts, ids, confidence, salary band, outlook; numbers validated | yes (wording) |

Both routing decisions are named functions on conditional edges (`route_after_clarity`,
`route_after_coverage` in `src/scout/nodes/`). The state is a typed `ScoutState` (`src/scout/state.py`)
with every field documented by the node that writes it; lists that several nodes or parallel branches
append to use reducers.

## Setup

Python 3.10+.

```bash
git clone https://github.com/Rajat6110/Talent-market-scout-agent.git
cd Talent-market-scout-agent
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then fill in the keys
```

Keys (all free or pay-as-you-go):

- `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` from <https://developer.adzuna.com/>
- **One LLM key, from any of three providers.** Set `LLM_PROVIDER` to `anthropic`, `openai` or `gemini`
  (or leave it as `auto` to use the first provider whose key is set), and fill in the matching key:

  | Provider | Key | Default model / fallback |
  |---|---|---|
  | Anthropic | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` / `claude-haiku-5-5` |
  | OpenAI | `OPENAI_API_KEY` | `gpt-6.2-sol` / `gpt-6-luna` |
  | Google Gemini | `GOOGLE_API_KEY` (or `GEMINI_API_KEY`) | `gemini-3.6-flash` / `gemini-3.5-flash-lite` |

  Override any model with `ANTHROPIC_MODEL`, `OPENAI_MODEL`, `GEMINI_MODEL` (and `*_FALLBACK_MODEL`).
  The CLI takes `--provider`, and the Streamlit sidebar has a provider picker.
- Optional LangSmith tracing: `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`.

## Run

```bash
python cli.py "Data Analyst, Bangalore"                       # clear request, no pause
python cli.py "Data Analyst, Bangalore" --provider gemini     # pick the LLM provider
python cli.py "Engineer, Texas" --out runs/engineer_texas     # pauses, asks, resumes; saves brief.json/.md/questions.md
python cli.py "Nurse, Ohio" --approve-plan                    # second pause: approve/edit the search plan
uvicorn web.server:app --reload                               # web app (FastAPI + custom page) -> http://localhost:8000
streamlit run app.py                                          # alternative Streamlit UI
```

No keys yet? Add `--offline` (or set `SCOUT_OFFLINE=1`). The agent then runs on bundled **synthetic**
Adzuna-shaped postings with a rule-based stand-in for the LLM. It exercises every path of the graph,
but the figures are illustrative, not market data.

```bash
python cli.py "Engineer, Texas" --offline --answers "Software" "All of Texas"
python scripts/rehearse.py            # 15 varied inputs end to end, reports any crash (add --live for real APIs)
python scripts/adzuna_smoke.py        # Phase-0 check: prints 50 real "data analyst" postings in India
```

## Tests

```bash
pytest -q        # 60 tests, no keys or network needed
```

Tests use saved Adzuna-format JSON, an `httpx.MockTransport` for API failures, a scripted LLM, and a
fake LangChain chat model that exercises the genuine `with_structured_output → with_retry →
with_fallbacks` path. There is one test per edge case: >200 postings (Send batching), niche role
(broadens twice, then continues), zero postings, vague request, vague answer (one follow-up, then
defaults), hourly pay normalisation, no salary data, Adzuna-predicted salaries kept apart, 429/5xx/
timeouts (backoff, then a structured error), auth failure (no pointless broadening), malformed LLM
output (fallback), an LLM that invents numbers (rejected and repaired), and both UI pauses
(Streamlit `AppTest`).

## What the brief contains

`MarketBrief` (`src/scout/schemas.py`) → JSON, rendered to Markdown by `render.py`:

- **summary**, 2-3 sentences
- **insights**: text, dimension (demand / pay / skills), confidence, `posting_count`, `evidence_ids`
- **recommendations**: job title (picked from the most common real titles), salary band (P25-P75, annual,
  one currency, marked as employer-disclosed or Adzuna estimates), top 5 skills
- **hiring_outlook**: exactly one of Favourable / Competitive / Hard to fill, a one-line reason, the score and its signals
- **run_notes**: questions and answers, plan review, postings fetched / deduped / analysed, every search attempt,
  retries used, batches, assumptions, warnings, data source and model
- **sources**: top 10 postings with ids, links and pay (evidence appendix)

### Confidence rule (code: `analytics.confidence_for`)

| Tag | Rule | Why |
|---|---|---|
| High | ≥ 30 supporting postings and a consistent signal | Around 30 observations, a median and a share are stable enough to quote |
| Medium | 10-29 postings, or ≥ 30 with a mixed signal | Directionally right; share with a caveat |
| Low | < 10 postings, or 10-29 with a mixed signal | Anecdotal |

"Mixed" means pay dispersion (P75 − P25) / median > 0.6, or no skill appears in even 20% of postings.
Adzuna-estimated pay is capped at Medium.

### Hiring outlook rule (code: `analytics.hiring_outlook`)

A 0-100 market-pressure score: volume (0-25, log of postings), employer breadth (0-20, log of distinct
employers), recency (0-20, share posted in the last 14 days), seniority (0-20, senior/lead share), pay
transparency (0-15, share disclosing pay). Below 35 → Favourable, 35-71 → Competitive, 72 or more → Hard to
fill. Override: fewer than 10 relevant postings → Hard to fill (scarcity), and zero postings → Hard to
fill with an "insufficient data" reason. The LLM only rephrases the reason and cannot change the rating.

### Pay handling

- Only employer-disclosed salaries feed the median and the band. Adzuna's `salary_is_predicted=1`
  estimates are reported separately and never mixed in.
- Each salary is converted to an annual figure: hourly × 2,080, daily × 260, monthly × 12. The period
  comes from text hints ("per hour", "per day", "LPA") checked against the value's magnitude.
- Pay is reported in the country's Adzuna currency unless the user asks for another one. Conversions use
  fixed approximate rates and are flagged in the assumptions.
- With fewer than 5 disclosed salaries, the band falls back to Adzuna estimates (clearly labelled) or is omitted.

## Project layout

```
src/scout/
  graph.py       build + compile the StateGraph (MemorySaver, InMemoryStore)
  state.py       ScoutState TypedDict, reducers, per-field docs
  schemas.py     every Pydantic model (LLM-facing and computed)
  nodes/         intake, clarity (+ router), search (+ router), analysis, brief
  tools.py       Adzuna client (httpx + tenacity), fixture client, search_jobs @tool
  analytics.py   relevance, dedupe, salary normalisation, stats, facts, confidence, outlook (pure Python)
  skills.py      alias map + canonicalisation + keyword fallback
  prompts.py     every prompt
  heuristics.py  deterministic fallback for every LLM call (and the offline "brain")
  llm.py         LLMProvider (structured output + retry + fallback) and ScriptedLLM
  render.py      MarketBrief → Markdown
  runner.py      start / resume helpers (thread_id, Command(resume=...))
  data/          synthetic Adzuna-shaped fixtures for tests and the offline demo
web/             FastAPI app + custom page   app.py  Streamlit UI   cli.py  terminal runner
tests/           pytest suite      scripts/ smoke test, fixture generator/recorder, rehearsal sweep
samples/         sample briefs     docs/    write-up, graph
```

## Web app

`web/server.py` is a small FastAPI backend; `web/static/` is a hand-built page (HTML, CSS, plain JS,
no build step). The page walks through request → questions → search plan → brief, shows the hiring
outlook as a market-pressure gauge, lists every insight with its confidence and posting ids, and offers
Markdown/JSON downloads. API:

| Endpoint | Does |
|---|---|
| `GET /api/config` | Providers, which keys are present, whether live mode is possible |
| `POST /api/runs` | Start a run: returns the brief, or a pause (`needs_input` with the questions or the plan) |
| `POST /api/runs/{thread_id}/resume` | Answer the pause on the same thread (`Command(resume=...)`) |

## Deploy

**Web app (Render, Railway, Fly.io, or any Docker host).** The repo has a `Dockerfile`. On Render: New →
Web Service → this repo → Docker. Add `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and one LLM key as environment
variables. Without keys it opens in demo mode. Without Docker, use the start command
`uvicorn web.server:app --host 0.0.0.0 --port $PORT`.

**Streamlit (alternative).** On share.streamlit.io, create an app from this repo with `app.py`, then paste
`.streamlit/secrets.toml.example` with real keys into Secrets.

## Known limitations

- **Truncated descriptions.** Adzuna returns about 500 characters per description, so skill counts
  undercount skills mentioned later in the ad.
- **Predicted salaries.** Many Adzuna salaries are model estimates. They are kept apart, but when few
  employers disclose pay, the band may rest on estimates (labelled as such).
- **Relevance filter is lexical.** A title must contain every core word of the role or of a searched variant.
  This drops some genuine matches with unusual titles and keeps a few loosely related ones.
- **The outlook is a heuristic** built from demand-side signals only. There is no candidate-supply data, so
  it is not a time-to-hire model. The weights are documented and easy to tune in `config.py`.
- **Period inference** can misread unusual pay formats (for example, a weekly rate) and treats them by magnitude.
- **Currency conversion** uses fixed approximate rates, not live FX.
- **Memory is in-process.** `MemorySaver` and `InMemoryStore` reset on restart. Production would use the
  Postgres checkpointer and store.
- **Offline mode is a demo, not data.** Its fixtures are synthetic, and its rule-based model is far less
  capable than a real LLM at judging ambiguity or extracting skills.

More detail: [docs/WRITEUP.md](docs/WRITEUP.md).
