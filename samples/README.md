# Sample runs

| Folder | Request | Data |
|---|---|---|
| `offline_demo/clear_data_analyst_bangalore/` | "Data Analyst, Bangalore" (goes straight through) | synthetic fixtures + scripted model |
| `offline_demo/ambiguous_engineer_texas/` | "Engineer, Texas" (pauses, answers: Software / All of Texas) | synthetic fixtures + scripted model |
| `offline_demo/niche_actuary_kochi/` | "Actuary, Kochi" (broadens twice, thin evidence) | synthetic fixtures + scripted model |

**The `offline_demo` briefs are not market data.** They were produced by the offline demo mode
(Adzuna-shaped synthetic postings and the rule-based stand-in for the LLM) to show the
pipeline end to end: the pause, broadening, batching, evidence ids and the brief format.
Their figures are illustrative only.

Live samples (real Adzuna postings + the real LLM) go in `samples/clear_data_analyst_bangalore/`
and `samples/ambiguous_engineer_texas/`. Generate them with your keys in `.env`:

```bash
./scripts/make_samples.sh
```
