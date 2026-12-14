# Regenerate the two required sample runs against live Adzuna + the LLM (needs .env keys).
# Windows PowerShell version of make_samples.sh. Run from anywhere:  .\scripts\make_samples.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python cli.py "Data Analyst, Bangalore" --user samples --out samples/clear_data_analyst_bangalore
# Answers are prompted interactively; to script them, add e.g.: --answers "Software" "All of Texas"
python cli.py "Engineer, Texas" --user samples --out samples/ambiguous_engineer_texas
