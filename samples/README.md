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

`offline_demo/` holds the same two requests plus a niche one ("Actuary, Kochi", which broadens twice),
produced by the keyless demo mode. **They are not market data.** The postings are synthetic and the
"model" is a rule-based stand-in, so the figures are illustrative only. They show the pipeline end to
end: the pause, broadening, batching, evidence ids and the brief format.
