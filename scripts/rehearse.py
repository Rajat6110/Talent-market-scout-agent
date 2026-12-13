"""Phase 6 sweep: run many role/location pairs end to end and report crashes.

    python scripts/rehearse.py            # offline (fixtures + scripted LLM)
    python scripts/rehearse.py --live     # real Adzuna + LLM (uses API quota)

Every clarifying question is answered vaguely ("not sure") to exercise the worst case.
"""
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
if "--live" not in sys.argv:
    os.environ["SCOUT_OFFLINE"] = "1"

from scout import config, runner  # noqa: E402
from scout.graph import build_graph  # noqa: E402
from scout.llm import default_llm  # noqa: E402
from scout.tools import default_jobs_client  # noqa: E402

CASES = ["Data Analyst, Bangalore", "Engineer, Texas", "Actuary, Kochi", "Software Engineer, London", "Nurse, Ohio",
         "Manager, India", "Desarrollador de software, Madrid", "Data Analyst, Tokyo", "Chef, Paris", "", "Senior remote Data Analyst in Mumbai paid in USD",
         "Registered Nurse in Columbus", "Underwater welder, Kochi", "Civil Engineer, Houston", "!!!, ???"]


def main() -> int:
    g = build_graph()
    failures = 0
    for case in CASES:
        ctx = config.ScoutContext(user_id="rehearsal", llm=default_llm(), jobs=default_jobs_client())
        t = time.time()
        try:
            r = runner.start(g, case, ctx)
            rounds = 0
            while r.paused:
                rounds += 1
                n = len(r.interrupt.get("questions", [])) or 1
                r = runner.resume(g, r.thread_id, ["not sure"] * n if r.interrupt["type"] == "clarification" else {"approved": True}, ctx)
            b = r.brief
            print(f"OK   {case!r:52} pauses={rounds} analysed={b.run_notes.postings_analysed:3} retries={b.run_notes.retries_used} "
                  f"outlook={b.hiring_outlook.rating:12} insights={len(b.insights)} ({time.time() - t:.1f}s)")
        except Exception:  # noqa: BLE001
            failures += 1
            print(f"FAIL {case!r}")
            traceback.print_exc()
    print(f"\n{len(CASES) - failures}/{len(CASES)} runs completed without a crash")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
