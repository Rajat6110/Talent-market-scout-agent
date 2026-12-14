# Sample runs

Each run folder has `brief.json`, `brief.md` and `questions.md` (the questions the agent asked and the
answers given).

| Folder | Request | What it shows |
|---|---|---|
| `clear_data_analyst_bangalore/` | "Data Analyst, Bangalore" | Clear request: no pause, straight to the brief |
| `ambiguous_engineer_texas/` | "Engineer, Texas" | Ambiguous request: pauses, asks about the kind of engineer and the area, resumes |

These two are produced from **live Adzuna postings and a real LLM** with:

```bash
./scripts/make_samples.sh        # needs ADZUNA_APP_ID, ADZUNA_APP_KEY and one LLM key in .env
```

The script asks the Texas questions in the terminal; answer "Software" and "All of Texas".

## Offline demo runs

`offline_demo/` holds runs from the keyless demo mode. **They are not market data.** The postings are
synthetic and the "model" is a rule-based stand-in, so the figures are illustrative only. They show how
the graph behaves on each path: the pause, broadening, batching, evidence ids and the brief format.

| Folder | Request | Path through the graph |
|---|---|---|
| `clear_data_analyst_bangalore/` | "Data Analyst, Bangalore" | Clear request, no pause |
| `clear_mechanical_engineer_houston/` | "Mechanical Engineer, Houston" | Clear request; one broadening round (longer date window), then enough postings |
| `ambiguous_engineer_texas/` | "Engineer, Texas" | Pauses with two questions (which engineer, which area); answers: Software / All of Texas |
| `ambiguous_nurse_ohio/` | "Nurse, Ohio" | Pauses with one question (whole state or one city); answer: All of Ohio. Hourly pay annualised |
| `large_senior_swe_london/` | "Senior Software Engineer, London" | Over 200 postings: skill extraction split into 3 parallel batches with `Send`; daily rates annualised |
| `broadened_data_engineer_gurgaon/` | "Data Engineer, Gurgaon" | Too few postings: broadens twice (synonyms and dates, then a wider area), then continues and says so |
| `niche_actuary_kochi/` | "Actuary, Kochi" | Niche role in a small city: broadens twice, thin evidence, Low confidence tags |

Regenerate them with, for example:

```bash
python cli.py "Nurse, Ohio" --offline --answers "All of Ohio" --out samples/offline_demo/ambiguous_nurse_ohio
```
