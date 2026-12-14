# Talent Market Scout Agent: write-up

## Architecture

The agent is a LangGraph `StateGraph` with 11 single-purpose nodes, two routing decisions on named
conditional edges, and two pauses (graph in the [README](../README.md#the-graph)). The state is one typed
`ScoutState`: the request and its clarification log, the search plan, every search attempt, the deduped
postings, per-posting skills, computed stats and facts, the brief, and `assumptions` and `warnings`
lists any node can append to. Fields written by parallel branches use `operator.add` reducers.

The central choice is **LLM for judgement, Python for numbers.** The model decides whether a request is
ambiguous, which titles to search, which tool calls to make, which skills a posting names and how to word
the brief. It never produces a figure. `analytics.py` turns the postings into *facts*, each with a value,
a posting count, evidence ids and a confidence tag from a fixed rule. The brief-writing call must cite a
`fact_id` for every insight, and a validator rejects any number not found in the cited fact (one corrective
retry, then code substitutes the computed sentence). The hiring outlook is a documented 0-100 score; the
model only rewords its reason. I chose this because the assessment weights traceability, and an LLM that
writes numbers will eventually invent one.

`search_jobs` is a LangChain `@tool` bound with `bind_tools`; the model chooses queries and pages, and the
node runs them in parallel under a call budget, logging each as a `SearchAttempt`. The tool returns a
one-line summary to the model and the postings as an artifact, so ad text never bloats the context. API
failures come back as structured errors that the graph routes on. Skill extraction fans out with `Send`,
one task per 100 postings. Every LLM call is `with_structured_output(Pydantic)`, retried once on malformed output, then
sent to a fallback model under a per-run circuit breaker; if both models fail, a rule in `heuristics.py` takes over and the run notes say so.

## Human-in-the-loop

`check_clarity` (LLM) judges the request; `route_after_clarity` sends unclear ones to `clarify`, which
calls `interrupt()` with 1-3 questions, each with a reason and suggested options. `MemorySaver`
checkpoints the run under its `thread_id`. The CLI or web app shows the questions and calls
`invoke(Command(resume=answers))` on the same thread; LangGraph re-runs `clarify`, where `interrupt()`
now returns the answers. `clarify` has no LLM call or side effect because it re-executes on resume.
`check_clarity` merges the answers ("Engineer" + "Software" → "Software Engineer"); a vague answer gets
one follow-up, and after two rounds the agent proceeds with defaults recorded as assumptions. An optional
second pause lets the user approve or edit the search plan before any API call. A LangGraph Store
remembers a user's chosen currency across runs.

## Failure modes (honest)

- **Skills undercount.** Adzuna returns ~500 characters per ad, so later-mentioned skills are missed.
- **Pay often rests on estimates.** Many Adzuna salaries are predicted. They are kept apart, but with
  fewer than five disclosed salaries the band falls back to labelled estimates or is omitted.
- **Lexical relevance filter.** It drops genuine matches with unusual titles ("Insights Associate").
- **The outlook is demand-only.** No candidate-supply data, so a busy metro can read "Hard to fill" even
  when talent is plentiful.
- **Broadening changes the question.** "Actuary, Kochi" can widen to all of India; the brief says so, but
  the figures then describe a wider market.
- **Pay period inference** can misread weekly or unusual formats.
- **Development was mostly offline.** My build environment could not reach Adzuna, so the graph was
  verified with Adzuna-format fixtures, mocked HTTP failures and a fake chat model (76 tests). Live runs
  depend on free-tier LLM rate limits. My first deployed runs took minutes per step because a slow
  model was retried at several layers; now each call has a 30 s cap, only malformed output is retried,
  and a per-run circuit breaker skips a model after it fails, so a run stays fast or fails visibly.

## What's next

Full job descriptions from a second, terms-compliant source for better skills. Daily snapshots for trends
(posting velocity, pay drift). A Postgres checkpointer and store for durable pauses. A golden-brief
evaluation set scored for number traceability and question quality. Per-query response caching to save
quota. A supply signal so the outlook becomes a real demand-versus-supply ratio.
