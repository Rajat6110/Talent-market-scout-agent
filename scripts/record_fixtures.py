"""Record real Adzuna responses as JSON fixtures (needs keys in .env).

    python scripts/record_fixtures.py

Writes tests/fixtures/live_<name>.json (raw API JSON) for a big-city, a niche and an
hourly-pay query. Keep them out of git if you prefer: they contain public job ads only.
"""
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from scout import config  # noqa: E402

QUERIES = {
    "data_analyst_bangalore": ("in", "data analyst", "Bangalore"),
    "actuary_kochi": ("in", "actuary", "Kochi"),
    "nurse_ohio": ("us", "registered nurse", "Ohio"),
    "software_engineer_london": ("gb", "software engineer", "London"),
}


def main() -> int:
    app_id, app_key = config.adzuna_credentials()
    if not (app_id and app_key):
        print("Set ADZUNA_APP_ID and ADZUNA_APP_KEY in .env first.")
        return 1
    out = ROOT / "tests" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    for name, (cc, what, where) in QUERIES.items():
        r = httpx.get(f"https://api.adzuna.com/v1/api/jobs/{cc}/search/1", timeout=15, params={
            "app_id": app_id, "app_key": app_key, "what": what, "where": where,
            "results_per_page": 50, "content-type": "application/json"})
        r.raise_for_status()
        (out / f"live_{name}.json").write_text(json.dumps(r.json(), indent=1))
        print(name, len(r.json().get("results", [])), "results")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
