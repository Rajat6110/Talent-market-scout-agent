# Talent Market Scout Agent

A human-in-the-loop **LangGraph** agent that turns a hiring request such as *"Data Analyst, Bangalore"*
into an evidence-backed talent market brief: how many jobs are open, what they pay, which skills
employers want, and how hard the role will be to fill.

It asks the user when the request is ambiguous, fetches real postings from the **Adzuna** jobs API
through LLM tool calling, broadens the search when the data is thin, and writes the brief as JSON
and Markdown. Every number in the brief is computed in Python and lists the posting ids behind it.

> **Design rule: the LLM handles judgement, Python handles numbers.** The model decides whether a
> request is clear, which titles to search, which tool calls to make, which skills a posting names
> and how to word the brief. Code computes every count, median, percentile, confidence tag and the
> hiring outlook. A validator rejects any number in the model's wording that is not in the computed
> facts, so every figure can be reproduced from the saved postings.

| | |
|---|---|
| **Live app** | <https://talent-market-scout-1he9.onrender.com> (paste your own keys under *Use your own keys*, or use Demo data; the free instance sleeps when idle, so the first load can take about a minute) |
| **Write-up (1 page)** | [docs/WRITEUP.md](docs/WRITEUP.md) |
| **Sample runs** | [samples/](samples/) |
| **Demo walkthrough** | https://www.loom.com/share/7b29b68910074ba7ba348e5107d53f68 |
| **Graph source** | [src/scout/graph.py](src/scout/graph.py) · [docs/graph.mmd](docs/graph.mmd) |

---

## Try it in one minute (no keys needed)

```bash
git clone https://github.com/Rajat6110/Talent-market-scout-agent.git
cd Talent-market-scout-agent
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python cli.py "Engineer, Texas" --offline              # pauses, asks 2 questions, resumes, prints the brief
pytest -q                                              # 81 tests, no keys or network
```

`--offline` runs the real graph on bundled **synthetic** Adzuna-shaped postings with a rule-based
stand-in for the LLM. It exercises every node, pause and retry, but its figures are illustrative,
not market data. For real briefs, add keys (below).

## Run it locally, step by step

You need Python 3.10 or newer and Git. Commands are shown for **Windows (PowerShell)** and
**macOS / Linux**.

**1. Get the code**

```bash
git clone https://github.com/Rajat6110/Talent-market-scout-agent.git
cd Talent-market-scout-agent
```

**2. Create a virtual environment and install**

```powershell
# Windows (PowerShell)
python -m venv .venv
.venv\Scripts\Activate.ps1        # if blocked: Set-ExecutionPolicy -Scope Process Bypass
pip install -r requirements.txt
```

```bash
# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**3. Check it works without any keys**

```bash
pytest -q                                   # 81 tests, all APIs mocked
python cli.py "Engineer, Texas" --offline   # synthetic data: asks 2 questions, then prints a brief
```

**4. Add your keys**

```powershell
copy .env.example .env      # Windows
```

```bash
cp .env.example .env        # macOS / Linux
```

Open `.env` and fill in `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and one LLM key (for example
`GOOGLE_API_KEY`). `.env` is git-ignored. See [Setup with real data](#setup-with-real-data).

**5. Run a real request in the terminal**

```bash
python cli.py "Data Analyst, Bangalore"     # clear request: no questions
python cli.py "Engineer, Texas"             # ambiguous: answer the questions it asks
```

**6. Or use the web app**

```bash
uvicorn web.server:app --reload             # then open http://localhost:8000
```

Click **Start scouting**, type a request, answer any questions, and read the brief. The page
starts on **Demo data** (no keys needed); pick **Live data** to use your keys.

**7. Regenerate the two required samples with live data**

```powershell
.\scripts\make_samples.ps1                # Windows
```

```bash
bash scripts/make_samples.sh               # macOS / Linux
```

Each run writes `brief.json`, `brief.md` and `questions.md` into
`samples/clear_data_analyst_bangalore/` and `samples/ambiguous_engineer_texas/`.

## Screenshots

These were taken in Demo mode (synthetic data), so the figures are illustrative.

| | |
|---|---|
| **Opening: every light is a job posting**<br>![Opening](docs/images/01-hero.png) | **How it works: the lights become the pay curve as you scroll**<br>![How it works](docs/images/02-how-it-works.png) |
| **A run in progress: the scout sweeps the city**<br>![Run](docs/images/03-run.png) | **Ambiguous request: the agent pauses and asks**<br>![Questions](docs/images/04-questions.png) |
| **The brief: outlook and typical pay**<br>![Brief](docs/images/05-brief.png) | **Skills and findings, with confidence tags**<br>![Findings](docs/images/06-findings.png) |

The intro film is [web/static/media/intro.mp4](web/static/media/intro.mp4) (15 seconds, no sound).

## Setup with real data

1. Get a free Adzuna key at <https://developer.adzuna.com/> (`ADZUNA_APP_ID`, `ADZUNA_APP_KEY`).
2. Get **one** LLM key from any of these providers:

   | Provider | Env var | Default model, then fallback models |
   |---|---|---|
   | Google Gemini | `GOOGLE_API_KEY` (or `GEMINI_API_KEY`) | `gemini-3.8-flash`, then `gemini-3.6-flash` and `gemini-3.5-flash-lite` |
   | Anthropic | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5`, `claude-haiku-5-5` |
   | OpenAI | `OPENAI_API_KEY` | `gpt-6.2-sol`, `gpt-6-luna` |

3. `cp .env.example .env` and fill in the keys. `LLM_PROVIDER=auto` picks the first provider whose key
   is set; set it to `gemini`, `anthropic` or `openai` to choose. Any model can be overridden with
   `GEMINI_MODEL`, `ANTHROPIC_MODEL` or `OPENAI_MODEL`. `.env` is git-ignored; no key is ever committed.

Python 3.10 or newer. Optional LangSmith tracing: `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY`.

## Run

**Terminal**

```bash
python cli.py "Data Analyst, Bangalore"                      # clear request: goes straight through
python cli.py "Engineer, Texas"                              # ambiguous: pauses, asks, resumes
python cli.py "Nurse, Ohio" --approve-plan                   # second pause: approve or edit the search plan
python cli.py "Data Analyst, Bangalore" --provider gemini --out runs/da_blr   # saves brief.json, brief.md, questions.md
```

**Web app**

```bash
uvicorn web.server:app --reload          # open http://localhost:8000
```

One page: a 15-second intro film (once per tab, can be skipped), then the request form over a live night city where every light stands for a job posting. Answer the questions, optionally review the plan, and read the brief: the hiring outlook, typical pay, skills to lead the ad with, and plain-English findings with confidence tags. Live
progress shows each graph step as it runs while the scout sweeps the city. Any LLM or API failure is shown in a red notice on the
brief instead of a silent spinner. A Live/Demo switch runs the same graph on synthetic data when no
keys are set.

**How the page is made.** Plain HTML, CSS and JavaScript, no build step. `web/static/city.js` is a small
WebGL engine for the city; `scene.js` ties it to scrolling and to the run in progress; `intro.js` plays the
film. The film is drawn by the same engine, frame by frame: with the server running,
`node scripts/film/render.mjs` rebuilds it (needs Playwright and ffmpeg). People who ask their system for
reduced motion get a still city and no autoplaying film. The lights are an illustration, not market data.

**Keys on the page.** Under *Use your own keys* a visitor can paste an Adzuna app ID and key and a
key for the chosen model, so a deployed copy works without any keys on the server. The keys stay in
that browser tab (`sessionStorage`), are sent only with that visitor's runs, and are used to build
that run's clients. The server keeps them in memory until the run ends and never writes them to disk,
logs, checkpoints or responses; any error text that contains a key is scrubbed. Server keys in `.env`
still work as before.

---

## How it works

### The graph

```mermaid
flowchart TD
    S([start]) --> intake
    intake --> check_clarity
    check_clarity -- "route_after_clarity: unclear" --> clarify
    clarify["clarify ⏸ interrupt()"] -- "Command(resume=answers), max 2 rounds" --> check_clarity
    check_clarity -- "clear, or rounds used" --> plan_search
    plan_search --> approve_plan["approve_plan ⏸ optional"]
    approve_plan --> fetch_postings["fetch_postings (LLM + search_jobs @tool)"]
    fetch_postings --> assess_coverage
    assess_coverage -- "route_after_coverage: too few, retries left" --> broaden_search
    broaden_search -- "at most 2 times" --> fetch_postings
    assess_coverage -- "enough, or retries used: Send × K batches" --> extract_skills
    assess_coverage -- "zero postings or API failure" --> analyse
    extract_skills --> analyse["analyse (pure Python)"]
    analyse --> write_brief
    write_brief --> E([end])
```

| Node | What it does | LLM? |
|---|---|---|
| `intake` | Parses the text into a typed `HiringRequest`; applies form fields and remembered preferences (Store) | no |
| `check_clarity` | `ClarityCheck`: is the request clear? If not, 1-3 targeted questions. After answers, merges them into a refined request | yes |
| `clarify` | **Pause 1.** `interrupt({questions, why, options})`. No LLM call or side effect, so re-running it on resume is safe | no |
| `plan_search` | `SearchPlan`: title variants, location, country, date range, target number of postings | yes |
| `approve_plan` | **Pause 2 (optional).** The user approves or edits the plan before any API call | no |
| `fetch_postings` | The model, with `search_jobs` bound via `bind_tools`, decides the calls; the node runs them in parallel under a budget, logs each one, dedupes | yes, tool calling |
| `assess_coverage` | Title-relevance filter; decides whether coverage is enough | no |
| `broaden_search` | Retry 1: more title synonyms and a longer date window. Retry 2: wider area (city, then region, then country) | yes |
| `extract_skills` | One parallel task per batch of 100 postings via `Send`; results merge through an `operator.add` reducer | yes |
| `analyse` | Demand, pay and skill statistics; evidence-backed facts with confidence tags | no |
| `write_brief` | The model writes the wording (`BriefDraft`); code attaches counts, ids, confidence, salary band and outlook, and validates every number | yes, wording only |

Both routing decisions are **named functions on conditional edges** (`route_after_clarity` in
`nodes/clarity.py`, `route_after_coverage` in `nodes/search.py`), so the graph, not a prompt, decides
where the run goes. A typical live run makes 8-12 LLM calls.

### The state

One `ScoutState` TypedDict ([src/scout/state.py](src/scout/state.py)); each field's docstring names the node that writes it.

| Group | Fields | Notes |
|---|---|---|
| Input | `raw_request`, `request_overrides` | Free text plus structured form fields |
| Request | `request`, `currency_explicit`, `clarity`, `clarification_log`, `clarify_rounds` | `clarification_log` is append-only (`operator.add`) and goes straight into the run notes |
| Search | `search_plan`, `plan_review`, `messages`, `search_attempts`, `raw_fetched`, `postings`, `relevant_postings`, `coverage`, `retry_count` | `messages` holds the tool-calling conversation (`add_messages`); every API call is logged in `search_attempts` |
| Analysis | `skill_results`, `batches`, `stats`, `facts` | `skill_results` merges the parallel `Send` branches through a reducer |
| Output | `brief`, `brief_markdown` | The Pydantic `MarketBrief` and its Markdown rendering |
| Cross-cutting | `assumptions`, `warnings` | Any node can append; both end up in the brief |

### Human-in-the-loop and resume

`clarify` calls `interrupt()` with a typed payload. `MemorySaver` checkpoints the run under its
`thread_id`. The CLI or the web app shows the questions and calls
`graph.invoke(Command(resume=answers), config={"thread_id": ...})`. LangGraph restores the state and
re-runs `clarify`, where `interrupt()` now returns the answers. `check_clarity` merges them
("Engineer" + "Software" becomes "Software Engineer"). A vague answer ("not sure") gets one sharper
follow-up; after two rounds the agent proceeds with stated defaults, which are recorded as assumptions.

### Why the numbers can be trusted

- **Facts first.** `analytics.py` turns the postings into facts, each with a value, a posting count,
  evidence ids and a confidence tag.
- **The model cites facts.** `BriefDraft` requires a `fact_id` for every insight.
- **Numbers are validated.** Any number in the model's text that is not in the cited fact is rejected.
  The model gets one corrective retry, then code replaces the sentence with the computed statement.
- **The outlook is computed.** The model can reword the reason but cannot change the rating.

### Confidence tags (`analytics.confidence_for`)

| Tag | Rule | Why |
|---|---|---|
| High | 30 or more supporting postings and a consistent signal | Around 30 observations, a median or a share is stable enough to quote |
| Medium | 10-29 postings, or 30+ with a mixed signal | Directionally right; share with a caveat |
| Low | Fewer than 10 postings, or 10-29 with a mixed signal | Directional only |

A signal is *mixed* when pay dispersion (P75 − P25) / median exceeds 0.6, or no skill appears in even
20% of postings. Insights based on Adzuna-estimated pay are capped at Medium.

### Hiring outlook (`analytics.hiring_outlook`)

A 0-100 market-pressure score built from five demand signals: volume (0-25, log of postings), employer
breadth (0-20, log of distinct employers), recency (0-20, share posted in the last 14 days), seniority
(0-20, senior or lead share) and pay transparency (0-15, share disclosing pay).

| Score | Outlook |
|---|---|
| Below 35 | Favourable |
| 35-71 | Competitive |
| 72 or more | Hard to fill |

Fewer than 10 relevant postings means Hard to fill (scarcity). Zero postings means Hard to fill with an
"insufficient data" reason. Weights and cut-offs live in `config.py`.

### Pay handling

- Only **employer-disclosed** salaries feed the median and the band. Adzuna's predicted salaries
  (`salary_is_predicted=1`) are reported separately and never mixed in.
- Every salary is annualised: hourly × 2,080, daily × 260, monthly × 12. The period comes from text
  hints ("per hour", "LPA") checked against the value's size.
- Pay is reported in the country's currency unless the user asks for another. Conversions use fixed
  approximate rates and are flagged in the assumptions.
- With fewer than 5 disclosed salaries, the band falls back to labelled Adzuna estimates or is left out.

### What the brief contains

`MarketBrief` ([src/scout/schemas.py](src/scout/schemas.py)), output as JSON and Markdown:

- **summary**: 2-3 sentences on the market
- **insights**: text, dimension (demand, pay or skills), confidence, `posting_count`, `evidence_ids`, and a
  plain-English *what this means* line for the client, written by a rule from the same numbers (no LLM, no new figures)
- **recommendations**: job title (the most common real title), salary band (P25-P75, annual, one currency) and the top 5 skills
- **hiring_outlook**: Favourable, Competitive or Hard to fill, with a one-line reason, the score and its signals
- **run_notes**: questions and answers, the plan review, postings fetched, deduped and analysed, every search attempt, retries, batches, assumptions and warnings
- **sources**: the top 10 postings with ids, links and pay

---

## Assessment requirements: where each one lives

| Requirement | Where |
|---|---|
| `StateGraph` with a typed state schema | `graph.py`, `state.py` |
| Clarifying pause with `interrupt()` and `Command(resume=...)` | `nodes/clarity.py::clarify`, `runner.py::resume` |
| Checkpointer so a paused run resumes on the same thread | `graph.py::make_checkpointer` (`MemorySaver`) |
| Conditional edges for both decisions | `route_after_clarity`, `route_after_coverage` |
| Jobs API as a LangChain `@tool` bound to the model | `tools.py::make_search_jobs_tool`, `nodes/search.py::fetch_postings` |
| Structured output through Pydantic | `schemas.py`, `llm.py::LLMProvider.structured` |
| Broaden at most twice, then continue and say so | `broaden_search`, `config.MAX_BROADEN_RETRIES`, run notes |
| Batching above 200 postings | `Send` fan-out in `route_after_coverage` |
| Skills counted once per posting, variants merged | `skills.py` (alias map), `analytics.compute_stats` |
| Brief as JSON and Markdown | `schemas.MarketBrief`, `render.py` |
| Edge cases: >200 postings, niche roles, vague input, messy pay, API errors | one test each in `tests/` |
| *Good to have:* minimal web UI that handles the pause | `web/` |
| *Good to have:* second pause to approve or edit the plan | `nodes/search.py::approve_plan` |
| *Good to have:* parallel batches with `Send` | `extract_skills` |
| *Good to have:* retries and a fallback model | `llm.py`: one retry on malformed output, then the fallback model, then a rule-based fallback; per-run circuit breaker |
| *Good to have:* deployable app | `Dockerfile`, `.devcontainer/`; visitors can paste their own keys on the page |
| *Stretch:* long-term memory with a LangGraph Store | `InMemoryStore`; an explicitly chosen currency and the default country are remembered per user (`nodes/intake.py`, `nodes/brief.py`); the page shows what is remembered and can forget it (`GET`/`DELETE /api/prefs/{user_id}`) |

## Robustness

| Situation | What happens |
|---|---|
| More than 200 postings | Skill extraction fans out in batches of 100 with `Send`; statistics use the full sample |
| Niche role or small place | Broadens twice (synonyms and dates, then a wider area), then continues and says so in the brief |
| Vague request or vague answer | Asks 1-3 questions; one follow-up for a vague answer; then proceeds with recorded defaults |
| Hourly, monthly or missing pay | Annualised; estimates kept apart; band omitted when evidence is too thin |
| Adzuna 429, 5xx or timeout | Backoff and retry (3 attempts), then a structured error in the run notes; a circuit breaker stops after 3 failures in a row |
| Bad Adzuna key | Stops at once without pointless broadening; the brief says why |
| Malformed LLM output | One retry, then the fallback model, then a rule-based fallback; the run notes say which was used |
| Slow, rate-limited or failing LLM | 30 s cap per call and no hidden retries; a model that fails is skipped for the rest of the run, so a step never waits minutes |
| LLM invents a number | Rejected by the validator and repaired |

## Tests

```bash
pytest -q        # 81 tests, about 12 seconds, no keys or network
```

The suite uses saved Adzuna-format JSON, `httpx.MockTransport` for API failures, a scripted LLM, and a
fake LangChain chat model that runs the real `with_structured_output` path with retry, fallback and
the circuit breaker. It covers each edge case above, both pauses through the graph and the web API, provider
selection, and the number validator. `python scripts/rehearse.py` runs 15 varied requests end to end
and reports any crash.

## Project layout

```
src/scout/
  graph.py        builds and compiles the StateGraph (MemorySaver, InMemoryStore)
  state.py        ScoutState, reducers, per-field docs
  schemas.py      every Pydantic model, LLM-facing and computed
  nodes/          intake, clarity (+ router), search (+ router), analysis, brief
  tools.py        Adzuna client (httpx + tenacity), fixture client, search_jobs @tool
  analytics.py    relevance, dedupe, pay normalisation, stats, facts, confidence, outlook (pure Python)
  skills.py       skill alias map and canonicalisation
  prompts.py      every prompt in one place
  heuristics.py   rule-based fallback for every LLM call (also the offline "model")
  llm.py          provider setup: structured output, retry, fallback model
  render.py       MarketBrief to Markdown
  runner.py       start and resume helpers (thread_id, Command(resume=...))
  data/           synthetic Adzuna-shaped fixtures for tests and the offline demo
web/              FastAPI backend and a single static page
cli.py            terminal runner
tests/            pytest suite
scripts/          Adzuna smoke test, sample generator, rehearsal sweep
samples/          sample runs
docs/             write-up, graph source
```

**Web API** (`web/server.py`): `GET /api/config` lists providers and which keys are set.
`POST /api/runs` starts a run in the background and returns a `thread_id`. `GET /api/runs/{thread_id}`
returns progress, the pause payload or the brief. `POST /api/runs/{thread_id}/resume` answers a pause
on the same thread.

## Deploy

- **Docker (Render, Railway, Fly.io).** The repo has a `Dockerfile`. Add `ADZUNA_APP_ID`,
  `ADZUNA_APP_KEY` and one LLM key as environment variables. Without keys the app opens in demo mode.
  Without Docker, the start command is `uvicorn web.server:app --host 0.0.0.0 --port $PORT`.
- **GitHub Codespaces.** The dev container installs the requirements and starts the app on port 8000.
  Add keys as Codespaces secrets or in `.env`.

## Known limitations

- **Truncated descriptions.** Adzuna returns about 500 characters of each ad, so skills mentioned later
  are missed. Skill shares are lower bounds.
- **Predicted salaries.** Many Adzuna salaries are model estimates. They are kept apart, but when few
  employers disclose pay, the band may rest on labelled estimates.
- **Lexical relevance filter.** A title must contain the role's core words or a searched variant. It
  drops some genuine matches with unusual titles.
- **The outlook uses demand signals only.** There is no candidate-supply data, so it is not a
  time-to-hire model.
- **Pay period inference** can misread unusual formats, such as weekly rates.
- **Currency conversion** uses fixed approximate rates, not live FX.
- **Memory is in-process.** `MemorySaver` and `InMemoryStore` reset on restart; production would use
  the Postgres checkpointer and store.
- **Offline mode is a demo, not data.** Its postings are synthetic and its rule-based "model" is far
  weaker than a real LLM at judging ambiguity.

More in the [write-up](docs/WRITEUP.md).
