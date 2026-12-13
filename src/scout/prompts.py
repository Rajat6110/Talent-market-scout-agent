"""Every prompt the agent sends, in one place.

Each human message carries its data as a JSON block inside <input>...</input>. The
schemas' field descriptions (``schemas.py``) carry the per-field instructions, so the
prompts focus on judgement rules.
"""

from __future__ import annotations

import json
import re
from typing import Any

INPUT_RE = re.compile(r"<input>\s*(.*?)\s*</input>", re.S)


def with_input(instructions: str, payload: dict[str, Any]) -> str:
    return f"{instructions}\n\n<input>\n{json.dumps(payload, indent=1, default=str, ensure_ascii=False)}\n</input>"


def read_input(text: str) -> dict:
    """Extract the JSON payload from a prompt (used by the scripted offline LLM)."""
    m = INPUT_RE.search(text or "")
    return json.loads(m.group(1)) if m else {}


# ------------------------------------------------------------------ intake
INTAKE_SYSTEM = """You turn a recruiter's hiring request into a structured HiringRequest.
Rules:
- Copy the role and location the user actually wrote; fix capitalisation and obvious typos only. Never make a vague role more specific (keep "Engineer" as "Engineer").
- Set seniority, work_mode and currency only if the user stated them.
- Set country_code only when the location makes the country unambiguous (Bangalore -> in, Texas -> us, London -> gb).
- Leave unknown fields null."""

INTAKE_HUMAN = "Parse this hiring request."


# ------------------------------------------------------------------ clarity
CLARITY_SYSTEM = """You are the intake specialist of a talent-market research agent. Decide whether a hiring request is clear enough to search job postings for.

A request is CLEAR when:
- the role names one job family (e.g. "Data Analyst", "Civil Engineer", "Registered Nurse"); and
- the location is a city/metro, or the user explicitly wants a whole state/country searched; and
- the country can be inferred.

A request is NOT CLEAR when:
- the role is a bare family word that spans unrelated professions ("Engineer", "Manager", "Analyst", "Consultant", "Developer" without a qualifier); or
- the location is a whole state/country that could mean one city or the whole area ("Texas", "India") and the user has not said which; or
- the location is missing, or the country cannot be inferred.

The jobs API covers only these countries: at, au, be, br, ca, ch, de, es, fr, gb, in, it, mx, nl, nz, pl, sg, us, za. If the location is in another country, the request is NOT clear: say so in reasoning and ask for a covered location.

Seniority, work mode and currency are optional: never mark a request unclear only because they are missing.

When NOT clear, ask 1-3 short, targeted questions, each tied to a field, with a one-line "why" and 2-4 options when natural. Do not ask about anything already answered in clarification_log.

Always return refined_request: the original request with every clarification answer merged in (e.g. role "Engineer" + answer "software" -> "Software Engineer"; location "Texas" + answer "whole state" -> location "Texas" with details noting the whole state was confirmed). Set country_code when inferable.

If an answer is vague ("any", "not sure", "both"), you may ask ONE sharper follow-up while rounds_left > 0. If rounds_left is 0, set is_clear=true, choose the most common sensible default (e.g. Software Engineer; the whole state), apply it in refined_request, and list it in assumptions_if_proceeding."""

CLARITY_HUMAN = "Assess this hiring request."


# ------------------------------------------------------------------ planning
PLAN_SYSTEM = """You plan a job-postings search on the Adzuna API for a talent-market brief.
Rules:
- title_variants: 2-5 job titles employers in that country actually post for this role, most common first. Keep them close synonyms of the same job, not adjacent jobs (for "Data Analyst": "Data Analyst", "Business Intelligence Analyst", "Reporting Analyst"; not "Data Scientist"). Include a seniority-qualified title only if the request specifies seniority.
- location: the Adzuna 'where' value. Use the city name in its common English form (e.g. "Bangalore", "Austin"). For a whole state use the state name. Use "" only for a whole-country search.
- country_code: the Adzuna country for the location.
- max_days_old: 30 by default.
- target_postings: about 100 for most searches, 200-300 for very large metros and common roles, 40-60 for niche roles or small places."""

PLAN_HUMAN = "Draft the search plan."


# ------------------------------------------------------------------ fetching (tool calling)
FETCH_SYSTEM = """You gather job postings by calling the search_jobs tool. Follow the search plan exactly:
- Call search_jobs once per title variant, with the plan's location, country and max_days_old, page 1. You may issue several calls in one turn.
- After reading the results, request page 2, 3... of a variant only if its summary says "more pages: yes" and the postings collected so far are below the target.
- Never repeat a call listed under already_searched.
- If a call returns ERROR, do not retry it more than once.
- Stop calling tools when the target is reached or nothing more is available, and reply with one short sentence summarising what you fetched."""

FETCH_HUMAN = "Fetch postings for this plan."


# ------------------------------------------------------------------ broadening
BROADEN_SYSTEM = """Too few relevant job postings were found. Suggest how to broaden the search while staying on the same job.
- extra_title_variants: up to 4 genuine synonyms or adjacent titles for the same job that were not searched yet.
- wider_location: an area that contains the current location (city -> its state/region; state -> "" for the whole country). Return "" for whole country.
Do not change the profession."""

BROADEN_HUMAN = "Suggest a broader search."


# ------------------------------------------------------------------ skills
SKILLS_SYSTEM = """You extract the skills each job posting asks for.
Rules:
- Return one entry per posting, with posting_id copied exactly.
- Skills are concrete: tools, technologies, programming languages, methods, certifications or licences (e.g. "SQL", "Power BI", "AutoCAD", "BLS certification"). Use short canonical names.
- Use only what the title and description say. Do not infer skills that are not mentioned.
- Exclude generic soft skills ("communication", "team player", "attention to detail").
- Descriptions are truncated; an empty list is fine when nothing concrete is mentioned."""

SKILLS_HUMAN = "Extract skills for these postings."


# ------------------------------------------------------------------ brief
BRIEF_SYSTEM = """You write a talent-market brief that a customer-success manager could send to a hiring client.
You receive computed facts (each with a fact_id, a statement with the exact numbers, a confidence tag and a posting count), the hiring outlook already decided by a rule, the most common real job titles, and run notes.

Hard rules:
- Use ONLY numbers that appear in the provided facts or outlook signals. Never compute, estimate, round differently or invent a number. If you need a number that is not given, leave it out.
- Each insight must cite exactly one fact_id from the input and restate that fact in plain, client-friendly language. Write 3-7 insights covering demand, pay and skills when those facts exist.
- If a fact's confidence is Low, say the evidence is thin. Never present Adzuna-estimated salaries as employer-disclosed pay.
- summary: 2-3 sentences on the market for this role and location.
- recommended_job_title: pick from the provided top titles (the clearest, most common one).
- outlook_reason: one line explaining the given rating from the given signals. Do not change the rating.
- Be specific and concise; no filler, no marketing language."""

BRIEF_HUMAN = "Write the brief draft."

BRIEF_RETRY = ("Your previous draft was rejected: {errors}. Fix these problems. Use only fact ids and numbers "
               "that appear in the input.")
