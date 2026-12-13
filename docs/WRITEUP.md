# Talent Market Scout Agent: write-up

## Architecture

The agent is a LangGraph `StateGraph` with 11 single-purpose nodes, two routing decisions on
conditional edges, and two pauses (see the graph in the README). The state is one typed `ScoutState`:
the request and its clarification log, the search plan, every search attempt, the deduped postings,
the per-posting skills, the computed stats and facts, the brief, plus `assumptions` and `warnings`
lists that any node can append to. Each field is documented with the node that writes it.

The main design choice is **LLM for judgement, Python for numbers.** The model decides whether a
request is ambiguous, which job titles to search, which tool calls to make, which skills a posting
names, and how to phrase the brief. It never produces a figure. `analytics.py` computes demand, pay and
skill statistics and turns them into *facts*, each with a posting count, evidence ids and a confidence
tag from a fixed rule. The brief-writing call receives those facts and must cite a `fact_id` for every
insight. A validator then rejects any number that does not appear in the cited fact. The model gets
one corrective retry, after which code replaces the offending text with the computed statement. The
hiring outlook is a documented 0-100 score; the model only rewords its reason. As a result, every
figure in a brief can be reproduced by re-running `compute_stats` on the saved postings.

Every LLM call uses `with_structured_output(PydanticModel)` with `.with_retry()` and
`.with_fallbacks([cheaper model])`. If both models fail, a deterministic rule in `heuristics.py`
takes over and the run notes say so, so a malformed response never crashes a run. The same rules
power a keyless offline mode, used by the 60-test suite.

Tool calling works as follows. `search_jobs` is a LangChain `@tool` bound with `bind_tools`. The model
chooses the queries and pages. The node executes them under a call budget, skips repeats, and logs each
call as a `SearchAttempt`. The tool returns a one-line summary to the model and the postings as an
artifact, so ad text never bloats the conversation. API failures (429/5xx/timeouts after three
backoff attempts, bad credentials, unsupported country) come back as structured errors. The graph
routes on them instead of raising.

Above 40 postings, skill extraction fans out one `extract_skills` task per batch with `Send`, and the
results merge through an `operator.add` reducer. Statistics are always computed over the full sample.

## Human-in-the-loop

`check_clarity` (LLM) decides; `route_after_clarity` sends unclear requests to `clarify`, which calls
`interrupt()` with a typed payload: up to three questions, each with the field it resolves, a
one-line "why", and suggested options. The checkpoint is saved by `MemorySaver` under the run's
`thread_id`. The CLI or Streamlit app shows the questions and calls `graph.invoke(Command(resume=answers))`
on the same `thread_id`. LangGraph restores the state and re-runs `clarify` from the top, and this time
`interrupt()` returns the answers.

`clarify` deliberately contains no LLM call or side effect, because it is re-executed on resume. The
answers go back to `check_clarity`, which merges them ("Engineer" + "Software" → "Software Engineer").
A vague answer ("not sure") gets one sharper follow-up. After two rounds the agent proceeds with stated
defaults, which are recorded as assumptions.

An optional second pause, `approve_plan`, lets the user approve or edit the search plan before any API
call. Invalid edits are rejected and the original plan is kept. A LangGraph `InMemoryStore`, keyed by
user id, remembers an explicitly chosen currency and default country across runs.

## Failure modes (honest)

- **Skills undercount.** Adzuna truncates descriptions to about 500 characters, so skills mentioned
  later in an ad are missed. Top-skill shares are lower bounds.
- **Pay often rests on estimates.** Many Adzuna postings carry model-predicted salaries rather than
  employer-stated pay. The two are kept apart, but when fewer than five employers disclose pay, the band
  falls back to estimates (labelled as such) or is omitted.
- **Period inference is heuristic.** A monthly ₹45,000 is detected by magnitude, but weekly rates or
  odd formats can be misread.
- **The relevance filter is lexical.** "Data Analyst" keeps "Senior Data Analyst" and drops "Business
  Analyst", which is usually right. But it also drops genuine matches with unusual titles (for example,
  "Insights Associate") unless the planner searched that title.
- **The outlook is not a time-to-hire model.** It uses demand-side signals only (volume, employer
  breadth, recency, seniority, pay transparency), with no candidate supply. A big metro with many
  postings can score "Competitive" or "Hard to fill" even when talent is plentiful.
- **Broadening changes the question.** For "Actuary, Kochi" the second retry widens to Kerala or the
  whole country. The brief says so in its assumptions, but the figures then describe a wider market.
- **Live runs not yet rehearsed here.** The build environment could not reach Adzuna, so the code was
  verified against Adzuna-format fixtures, mocked HTTP and a fake chat model. The live sample briefs
  must be generated with real keys (`scripts/make_samples.sh`).

## What's next

Full job descriptions from a second, terms-compliant source to improve skills. Historical snapshots to
show trends (posting velocity, pay drift). A Postgres checkpointer and store for durable pauses and
memory. An evaluation set of golden briefs, scored for number traceability and question quality.
Caching Adzuna responses per query and day to save quota. A supply signal (for example, candidate
profiles) so the outlook becomes a real demand-versus-supply ratio.
