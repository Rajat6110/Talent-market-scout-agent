"""Deterministic, rule-based versions of every LLM judgement.

Used in two places:
* as the last-resort fallback when the LLM (and the fallback LLM) fail or return
  invalid output, so the run never crashes;
* as the "brain" of the scripted LLM in offline/demo mode and in tests.

They are intentionally simple; the real LLM generalises far better.
"""

from __future__ import annotations

import re
from typing import Optional

from . import config
from .schemas import (
    BriefDraft,
    BroadenPlan,
    ClarifyingQuestion,
    ClarityCheck,
    Fact,
    HiringOutlook,
    HiringRequest,
    InsightDraft,
    PostingSkills,
    SearchPlan,
    SkillBatch,
)
from .skills import keyword_skills

# ------------------------------------------------------------------ geography
US_STATES = {
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut", "delaware", "florida", "georgia",
    "hawaii", "idaho", "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts",
    "michigan", "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada", "new hampshire", "new jersey",
    "new mexico", "new york state", "north carolina", "north dakota", "ohio", "oklahoma", "oregon", "pennsylvania",
    "rhode island", "south carolina", "south dakota", "tennessee", "texas", "utah", "vermont", "virginia", "washington state",
    "west virginia", "wisconsin", "wyoming",
}
IN_STATES = {"karnataka", "maharashtra", "kerala", "tamil nadu", "telangana", "andhra pradesh", "gujarat", "rajasthan",
             "uttar pradesh", "west bengal", "haryana", "punjab", "madhya pradesh", "bihar", "odisha", "delhi ncr"}
COUNTRIES = {"india": "in", "united states": "us", "usa": "us", "us": "us", "america": "us", "united kingdom": "gb",
             "uk": "gb", "england": "gb", "britain": "gb", "canada": "ca", "australia": "au", "germany": "de", "france": "fr",
             "singapore": "sg", "netherlands": "nl", "new zealand": "nz", "south africa": "za", "brazil": "br", "mexico": "mx",
             "poland": "pl", "spain": "es", "italy": "it", "austria": "at", "belgium": "be", "switzerland": "ch"}
CITY_COUNTRY = {
    # India
    "bangalore": "in", "bengaluru": "in", "mumbai": "in", "pune": "in", "hyderabad": "in", "chennai": "in", "delhi": "in",
    "new delhi": "in", "gurgaon": "in", "gurugram": "in", "noida": "in", "kolkata": "in", "kochi": "in", "cochin": "in",
    "ahmedabad": "in", "jaipur": "in", "thiruvananthapuram": "in", "coimbatore": "in", "indore": "in", "chandigarh": "in",
    # US
    "austin": "us", "houston": "us", "dallas": "us", "san antonio": "us", "new york": "us", "san francisco": "us",
    "seattle": "us", "boston": "us", "chicago": "us", "los angeles": "us", "columbus": "us", "cleveland": "us",
    "cincinnati": "us", "atlanta": "us", "denver": "us", "miami": "us", "phoenix": "us", "san jose": "us",
    # UK / others
    "london": "gb", "manchester": "gb", "birmingham": "gb", "edinburgh": "gb", "glasgow": "gb", "leeds": "gb", "bristol": "gb",
    "toronto": "ca", "vancouver": "ca", "sydney": "au", "melbourne": "au", "berlin": "de", "munich": "de", "paris": "fr",
    "amsterdam": "nl", "singapore city": "sg",
}
CITY_REGION = {"bangalore": "Karnataka", "bengaluru": "Karnataka", "kochi": "Kerala", "cochin": "Kerala", "mumbai": "Maharashtra",
               "pune": "Maharashtra", "hyderabad": "Telangana", "chennai": "Tamil Nadu", "austin": "Texas", "houston": "Texas",
               "dallas": "Texas", "san antonio": "Texas", "columbus": "Ohio", "cleveland": "Ohio", "cincinnati": "Ohio",
               "san francisco": "California", "los angeles": "California", "san jose": "California", "manchester": "",
               "london": ""}
CURRENCY_WORDS = {"inr": "INR", "rupee": "INR", "rupees": "INR", "usd": "USD", "dollar": "USD", "dollars": "USD", "gbp": "GBP",
                  "pound": "GBP", "pounds": "GBP", "eur": "EUR", "euro": "EUR", "euros": "EUR", "cad": "CAD", "aud": "AUD", "sgd": "SGD"}

# role words that name a family, not a job: "Engineer" could be software, civil, mechanical...
AMBIGUOUS_ROLES = {"engineer", "manager", "analyst", "developer", "consultant", "designer", "associate", "executive",
                   "officer", "specialist", "technician", "scientist", "architect", "administrator", "coordinator",
                   "assistant", "lead", "director", "operator", "agent", "representative", "advisor", "staff", "worker"}
ROLE_OPTIONS = {
    "engineer": ["Software", "Civil", "Mechanical", "Electrical"],
    "manager": ["Product", "Project", "Sales", "Operations"],
    "analyst": ["Data", "Business", "Financial", "Security"],
    "developer": ["Frontend", "Backend", "Full Stack", "Mobile"],
    "designer": ["UX/UI", "Graphic", "Product", "Interior"],
    "consultant": ["Management", "IT", "SAP", "Sales"],
    "scientist": ["Data", "Research", "Clinical", "Applied ML"],
}
SYNONYMS = {
    "data analyst": ["Data Analyst", "Business Data Analyst", "Analytics Analyst", "BI Analyst", "Reporting Analyst"],
    "software engineer": ["Software Engineer", "Software Developer", "Backend Engineer", "Full Stack Engineer", "Application Developer"],
    "registered nurse": ["Registered Nurse", "RN", "Staff Nurse", "Nurse"],
    "nurse": ["Registered Nurse", "Staff Nurse", "Nurse"],
    "actuary": ["Actuary", "Actuarial Analyst", "Pricing Actuary", "Actuarial Consultant"],
    "civil engineer": ["Civil Engineer", "Structural Engineer", "Project Engineer", "Transportation Engineer"],
    "mechanical engineer": ["Mechanical Engineer", "Design Engineer", "Manufacturing Engineer"],
    "product manager": ["Product Manager", "Product Owner", "Technical Product Manager"],
    "data scientist": ["Data Scientist", "Machine Learning Engineer", "Applied Scientist"],
}
VAGUE_ANSWERS = {"", "any", "anything", "idk", "i don't know", "dont know", "don't know", "not sure", "no idea", "whatever",
                 "doesn't matter", "does not matter", "all", "everything", "either", "both", "na", "n/a", "?", "hmm", "skip",
                 "you decide", "no preference", "none"}


def is_vague_answer(ans: str) -> bool:
    a = (ans or "").strip().lower().rstrip(".!")
    return a in VAGUE_ANSWERS or len(a) < 2


def country_for(location: str) -> Optional[str]:
    loc = (location or "").lower()
    for name, cc in sorted({**COUNTRIES, **CITY_COUNTRY}.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", loc):
            return cc
    if any(re.search(rf"\b{s}\b", loc) for s in US_STATES | {"new york", "washington"}):
        return "us"
    if any(re.search(rf"\b{s}\b", loc) for s in IN_STATES):
        return "in"
    return None


def location_is_broad(location: str) -> bool:
    """True when the location is a whole state/country with no city."""
    loc = (location or "").strip().lower()
    if not loc:
        return True
    parts = [p.strip() for p in loc.split(",")]
    has_city = any(p in CITY_COUNTRY for p in parts) or any(c in loc for c in CITY_COUNTRY if len(c) > 4)
    broad = any(p in US_STATES or p in IN_STATES or p in COUNTRIES for p in parts)
    return broad and not has_city


# ------------------------------------------------------------------ intake
_SENIORITY = re.compile(r"\b(junior|jr|entry[- ]level|mid[- ]level|senior|sr|lead|principal|staff|head of)\b", re.I)


def parse_request(text: str) -> HiringRequest:
    raw = (text or "").strip()
    low = raw.lower()
    raw = re.sub(r"\([^)]*\)?", " ", raw).strip()  # "(junior, remote)" notes: keep flags from `low`, drop from fields
    seniority = None
    if m := _SENIORITY.search(raw):
        seniority = m.group(1).lower().replace("sr", "senior").replace("jr", "junior")
    work_mode = "remote" if "remote" in low else "hybrid" if "hybrid" in low else "onsite" if re.search(r"on[- ]?site|office", low) else None
    currency = next((v for k, v in CURRENCY_WORDS.items() if re.search(rf"\b{k}\b", low)), None)
    # split "role, location" or "role in location"
    m = re.match(r"^(.*?)\s+(?:in|at|based in)\s+(.+)$", raw, re.I)
    if "," in raw and not m:
        role, location = raw.split(",", 1)
    elif m:
        role, location = m.group(1), m.group(2)
    else:
        role, location = raw, ""
    clean = lambda s: re.sub(r"\b(remote|hybrid|on[- ]?site|paid in \w+|in (inr|usd|gbp|eur))\b", "", s, flags=re.I).strip(" ,.-")
    role, location = clean(role), clean(location)
    role = _SENIORITY.sub("", role).strip(" ,.-") or role
    return HiringRequest(role=role.title() if role.islower() else role, location=location.title() if location.islower() else location,
                         seniority=seniority, work_mode=work_mode, currency=currency, country_code=country_for(location))


# ------------------------------------------------------------------ clarity
def clarity_check(req: HiringRequest, log: list[dict], rounds_used: int) -> ClarityCheck:
    req = req.model_copy(deep=True)
    # merge answers (most recent last)
    for qa in log:
        ans, field = (qa.get("answer") or "").strip(), qa.get("field") or ""
        if is_vague_answer(ans):
            continue
        if field == "role":
            base = req.role.strip()
            req.role = ans.title() if base.lower() in ans.lower() else f"{ans.strip().title()} {base}"
        elif field == "location":
            low = ans.lower()
            if re.search(r"whole|entire|all of|statewide|anywhere|across", low):
                if "whole" not in (req.details or "").lower():
                    req.details = ((req.details or "") + f" Search area: whole {req.location} (confirmed).").strip()
            else:
                req.location = ans.title() if ans.islower() else ans
        elif field == "seniority":
            req.seniority = ans.lower()
    req.country_code = req.country_code or country_for(req.location.replace(" (whole state)", ""))

    questions: list[ClarifyingQuestion] = []
    missing: list[str] = []
    assumptions: list[str] = []
    role_core = req.role.strip().lower()
    if not role_core or role_core in AMBIGUOUS_ROLES:
        missing.append("role")
        opts = ROLE_OPTIONS.get(role_core, [])
        questions.append(ClarifyingQuestion(
            field="role", question=f"What kind of {req.role or 'role'} do you mean?" + (f" For example {', '.join(opts[:3])}." if opts else ""),
            why=f"'{req.role}' covers several unrelated job families with different pay and skills.", options=opts))
        default = (opts[0] + " " + req.role) if opts else req.role
        assumptions.append(f"Assumed '{default}' because the role family was not specified.")
    if not req.location.strip():
        missing.append("location")
        questions.append(ClarifyingQuestion(field="location", question="Which city or region should I search?",
                                            why="Pay and demand vary strongly by location.", options=[]))
        assumptions.append("Assumed a country-wide search because no location was given.")
    elif location_is_broad(req.location) and "(whole state)" not in req.location and "whole" not in (req.details or "").lower():
        missing.append("location")
        questions.append(ClarifyingQuestion(
            field="location", question=f"Should I cover all of {req.location}, or focus on one city?",
            why="A single metro gives sharper pay and demand figures than a whole state or country.",
            options=[f"All of {req.location}"] + _cities_in(req.location)))
        assumptions.append(f"Assumed the whole of {req.location} as the search area.")
    if req.country_code is None and req.location.strip():
        missing.append("country")
        questions.append(ClarifyingQuestion(field="location", question=f"Which country is '{req.location}' in?",
                                            why="The jobs API is searched per country.", options=["India", "United States", "United Kingdom"]))
    is_clear = not questions
    if is_clear:
        reasoning = f"'{req.role}' in '{req.location}' is specific enough to search."
    else:
        reasoning = "Ambiguous: " + ", ".join(sorted(set(missing))) + "."
    if rounds_used >= config.MAX_CLARIFY_ROUNDS:
        # out of rounds: apply the defaults so the run can continue
        for q in questions:
            if q.field == "role" and q.options:
                req.role = f"{q.options[0]} {req.role}"
        if req.country_code is None:
            req.country_code = "us"
            assumptions.append("Assumed the United States because the country could not be determined.")
    return ClarityCheck(is_clear=is_clear, missing_fields=sorted(set(missing)), questions=questions[:3], reasoning=reasoning,
                        refined_request=req, assumptions_if_proceeding=assumptions)


def _cities_in(region: str) -> list[str]:
    r = region.lower().strip()
    return [c.title() for c, reg in CITY_REGION.items() if reg.lower() == r][:3]


# ------------------------------------------------------------------ search planning
def search_plan(req: HiringRequest) -> SearchPlan:
    role = re.sub(r"\s+", " ", req.role).strip()
    variants = SYNONYMS.get(role.lower(), [role])
    if role.lower() not in [v.lower() for v in variants]:
        variants = [role, *variants]
    if req.seniority and req.seniority not in ("mid", "mid-level"):
        variants = [f"{req.seniority.title()} {role}"] + variants
    loc = req.location.replace("(whole state)", "").strip()
    if loc.lower() in COUNTRIES:
        loc = ""
    cc = req.country_code or country_for(req.location) or "us"
    big_metros = {"bangalore", "bengaluru", "london", "new york", "mumbai", "san francisco"}
    target = 250 if loc.lower() in big_metros else config.DEFAULT_TARGET_POSTINGS
    return SearchPlan(title_variants=variants[:3], location=loc.split(",")[0].strip() if loc else "", country_code=cc,
                      max_days_old=config.DEFAULT_MAX_DAYS_OLD, target_postings=target,
                      rationale="Common title variants for the role in the requested area (rule-based plan).")


def broaden_plan(plan: SearchPlan, req: HiringRequest, retry: int) -> BroadenPlan:
    searched = {v.lower() for v in plan.title_variants}
    pool = SYNONYMS.get(req.role.lower(), [])
    core = req.role.split()[-1] if req.role.split() else req.role
    extra = [v for v in pool if v.lower() not in searched][:3]
    if not extra and core.lower() not in searched:
        extra = [core]
    loc = plan.location.lower()
    wider = CITY_REGION.get(loc, "")
    return BroadenPlan(extra_title_variants=extra, wider_location=wider,
                       reasoning=f"Add synonyms; widen '{plan.location or 'country'}' to '{wider or 'whole country'}'.")


# ------------------------------------------------------------------ skills
def skills_for(postings: list[dict]) -> SkillBatch:
    return SkillBatch(results=[PostingSkills(posting_id=p["id"], skills=keyword_skills(f"{p.get('title', '')} {p.get('description', '')}"))
                               for p in postings])


# ------------------------------------------------------------------ brief wording
def brief_draft(facts: list[Fact], outlook: HiringOutlook, top_titles: list[str], req: HiringRequest) -> BriefDraft:
    order = ["demand_volume", "top_employers", "pay_range", "pay_disclosure", "top_skills", "demand_recency", "seniority_mix",
             "pay_predicted", "work_mode", "lead_skill"]
    chosen = sorted(facts, key=lambda f: order.index(f.fact_id) if f.fact_id in order else 99)[:7]
    insights = [InsightDraft(fact_id=f.fact_id, text=f.statement) for f in chosen] or \
        [InsightDraft(fact_id="none", text="No relevant postings were found, so no market insight can be stated.")]
    by_id = {f.fact_id: f for f in facts}
    if "demand_volume" in by_id:
        summary = by_id["demand_volume"].statement
        if "pay_range" in by_id:
            summary += " " + by_id["pay_range"].statement
        elif "pay_disclosure" in by_id:
            summary += " " + by_id["pay_disclosure"].statement
        summary += f" Hiring outlook: {outlook.rating}."
    else:
        summary = (f"No relevant postings for {req.role} in {req.location or 'the requested area'} were found, so the market "
                   f"cannot be sized from live data. Treat this as a niche search and validate with other sources.")
    return BriefDraft(summary=summary, insights=insights, recommended_job_title=(top_titles[0] if top_titles else req.role),
                      outlook_reason=outlook.reason)
