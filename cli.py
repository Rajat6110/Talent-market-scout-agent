"""Terminal runner. Handles the clarifying pause (and the optional plan-approval pause).

    python cli.py "Data Analyst, Bangalore"
    python cli.py "Engineer, Texas" --out samples/ambiguous_engineer_texas
    python cli.py "Nurse, Ohio" --approve-plan
    python cli.py "Data Analyst, Bangalore" --offline        # no keys: fixtures + scripted LLM

Answers can be given non-interactively for scripted runs:
    python cli.py "Engineer, Texas" --answers "Software" "All of Texas"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Talent Market Scout Agent")
    ap.add_argument("request", help='Hiring request, e.g. "Data Analyst, Bangalore"')
    ap.add_argument("--offline", action="store_true", help="Use bundled synthetic fixtures + scripted LLM (no keys)")
    ap.add_argument("--provider", choices=["anthropic", "openai", "gemini"],
                    help="LLM provider (default: LLM_PROVIDER env, else the first provider with a key)")
    ap.add_argument("--approve-plan", action="store_true", help="Pause to approve/edit the search plan before fetching")
    ap.add_argument("--user", default=os.getenv("USER", "cli-user"), help="User id for remembered preferences")
    ap.add_argument("--answers", nargs="*", help="Pre-supplied answers to clarifying questions, in order (skips prompts)")
    ap.add_argument("--out", help="Directory to save brief.json, brief.md and questions.md")
    args = ap.parse_args(argv)
    if args.offline:
        os.environ["SCOUT_OFFLINE"] = "1"

    from scout import config, runner
    from scout.graph import build_graph
    from scout.llm import default_llm, missing_llm_key
    from scout.tools import default_jobs_client

    if not config.offline_mode():
        problems = []
        if not all(config.adzuna_credentials()):
            problems.append("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set")
        if key := missing_llm_key(args.provider):
            problems.append(f"{key} is not set (provider: {config.llm_settings(args.provider).provider}; "
                            f"use --provider anthropic|openai|gemini with the matching key)")
        if problems:
            print("Cannot run live: " + "; ".join(problems) + ".\nAdd them to .env, or run with --offline for the demo mode.")
            return 2

    ctx = config.ScoutContext(user_id=args.user, require_plan_approval=args.approve_plan,
                              llm=default_llm(args.provider), jobs=default_jobs_client())
    graph = build_graph()
    preset = list(args.answers or [])
    asked: list[dict] = []

    model = "scripted rules (offline)" if config.offline_mode() else config.llm_settings(args.provider).model
    print(f"\n▶ Request: {args.request}   (model: {model})\n")
    res = runner.start(graph, args.request, ctx)
    while res.paused:
        payload = res.interrupt
        if payload["type"] == "clarification":
            print(f"⏸  I need a little more detail (round {payload['round']}/{payload['max_rounds']}): {payload['reasoning']}")
            answers = []
            for q in payload["questions"]:
                opts = f"  [{' / '.join(q['options'])}]" if q.get("options") else ""
                print(f"   ? {q['question']}{opts}\n     ({q['why']})")
                ans = preset.pop(0) if preset else input("     > ").strip()
                if preset is not None and args.answers is not None:
                    print(f"     > {ans}")
                answers.append(ans)
                asked.append({"question": q["question"], "why": q["why"], "answer": ans})
            res = runner.resume(graph, res.thread_id, answers, ctx)
        elif payload["type"] == "plan_approval":
            print("⏸  Proposed search plan:\n" + json.dumps(payload["plan"], indent=2))
            raw = input("   Approve? [Enter = yes, or JSON edits e.g. {\"max_days_old\": 14}] > ").strip()
            decision = {"approved": True}
            if raw and raw.lower() not in {"y", "yes"}:
                try:
                    decision["edits"] = json.loads(raw)
                except json.JSONDecodeError:
                    print("   Could not parse edits; using the plan as proposed.")
            res = runner.resume(graph, res.thread_id, decision, ctx)
        else:
            print("Unknown pause type; stopping.")
            return 1

    print("\n" + (res.markdown or "No brief produced."))
    if args.out and res.brief:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / "brief.json").write_text(res.brief.model_dump_json(indent=2))
        (out / "brief.md").write_text(res.markdown)
        if asked:
            qs = ["# Clarifying questions", "", f"Request: **{args.request}**", ""]
            for i, a in enumerate(asked, 1):
                qs += [f"{i}. **Q:** {a['question']}  ", f"   _Why:_ {a['why']}  ", f"   **A:** {a['answer'] or '(no answer)'}", ""]
        else:
            qs = ["# Clarifying questions", "", f"Request: **{args.request}**", "", "None asked: the request was clear, so the graph skipped the pause."]
        (out / "questions.md").write_text("\n".join(qs) + "\n")
        print(f"Saved brief.json, brief.md and questions.md to {out}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
