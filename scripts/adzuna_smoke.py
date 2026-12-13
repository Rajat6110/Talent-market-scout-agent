"""Phase 0 gate: print 50 postings for "data analyst" in India.

Live (needs ADZUNA_APP_ID / ADZUNA_APP_KEY):   python scripts/adzuna_smoke.py
Offline (bundled synthetic fixtures):          python scripts/adzuna_smoke.py --offline
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from scout import config  # noqa: E402
from scout.tools import AdzunaClient, FixtureJobsClient  # noqa: E402


def main() -> int:
    offline = "--offline" in sys.argv
    app_id, app_key = config.adzuna_credentials()
    if not offline and not (app_id and app_key):
        print("No Adzuna keys in .env - pass --offline to use the bundled fixtures.")
        return 1
    client = FixtureJobsClient() if offline else AdzunaClient(app_id, app_key)
    res = client.search(what="data analyst", where="", country="in", max_days_old=30, page=1)
    if res.error:
        print("ERROR:", res.error)
        return 1
    print(f"source={client.source_name}  total_available={res.total_available}  page_results={len(res.postings)}")
    for i, p in enumerate(res.postings, 1):
        pay = f"{p.salary_min:,.0f}-{p.salary_max:,.0f}{' (predicted)' if p.salary_is_predicted else ''}" if p.has_salary else "-"
        print(f"{i:2}. [{p.id}] {p.title} | {p.company} | {p.location} | {p.created:%Y-%m-%d} | {pay}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
