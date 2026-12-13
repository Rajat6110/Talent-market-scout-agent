#!/usr/bin/env bash
# Regenerate the two required sample runs against live Adzuna + the LLM (needs .env keys).
set -euo pipefail
cd "$(dirname "$0")/.."
python cli.py "Data Analyst, Bangalore" --user samples --out samples/clear_data_analyst_bangalore
# Answers are prompted interactively; to script them, add e.g.: --answers "Software" "All of Texas"
python cli.py "Engineer, Texas" --user samples --out samples/ambiguous_engineer_texas
