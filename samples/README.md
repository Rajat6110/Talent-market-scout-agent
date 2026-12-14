# Sample runs

Every run folder holds the three files the assessment asks for:

- `brief.json`: the full brief as structured JSON (the `MarketBrief` Pydantic model)
- `brief.md`: the same brief as readable Markdown
- `questions.md`: the clarifying questions the agent asked, why it asked each one, and the answers given

## The two required runs

| Request | Type | Folder | What happens |
|---|---|---|---|
| "Data Analyst, Bangalore" | Clear | [`offline_demo/clear_data_analyst_bangalore/`](offline_demo/clear_data_analyst_bangalore/) | No pause. The agent plans the search, fetches postings, extracts skills and writes the brief. `questions.md` records that no questions were needed. |
| "Engineer, Texas" | Ambiguous | [`offline_demo/ambiguous_engineer_texas/`](offline_demo/ambiguous_engineer_texas/) | The graph pauses with `interrupt()` and asks two questions: which kind of engineer, and which part of Texas. It resumes on the same thread with the answers "Software" and "All of Texas", then writes a brief for Software Engineer, Texas. |

These runs come from the keyless demo mode (`--offline`). It runs the real graph end to end, with every
node, pause, router and retry, but the postings are synthetic Adzuna-shaped fixtures and the model is a
rule-based stand-in. **The figures are illustrative, not market data**, and each brief's run notes say so.

To produce the same two runs from live Adzuna postings and a real LLM, put your keys in `.env` and run:

```bash
bash scripts/make_samples.sh          # macOS / Linux
.\scripts\make_samples.ps1            # Windows PowerShell
```

The script writes to `samples/clear_data_analyst_bangalore/` and `samples/ambiguous_engineer_texas/`.
When it asks the Texas questions, answer "Software" and "All of Texas".

## More runs: one for each path through the graph

| Folder | Request | Path through the graph |
|---|---|---|
| `clear_mechanical_engineer_houston/` | "Mechanical Engineer, Houston" | Clear request; one broadening round (longer date window), then enough postings |
| `ambiguous_nurse_ohio/` | "Nurse, Ohio" | Pauses with one question (whole state or one city); answer: All of Ohio. Hourly pay annualised |
| `large_senior_swe_london/` | "Senior Software Engineer, London" | Over 200 postings: skill extraction split into 3 parallel batches with `Send`; daily rates annualised |
| `broadened_data_engineer_gurgaon/` | "Data Engineer, Gurgaon" | Too few postings: broadens twice (synonyms and dates, then a wider area), then continues and says so |
| `niche_actuary_kochi/` | "Actuary, Kochi" | Niche role in a small city: broadens twice, thin evidence, Low confidence tags |

All are in `offline_demo/` and can be regenerated, for example:

```bash
python cli.py "Nurse, Ohio" --offline --answers "All of Ohio" --out samples/offline_demo/ambiguous_nurse_ohio
```
