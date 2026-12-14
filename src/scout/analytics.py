"""Pure-Python analytics: relevance, dedupe, salary normalisation, statistics, facts,
confidence tags and the hiring-outlook rule.

Nothing here calls an LLM. Every number that can appear in a brief is produced by a
function in this module from the saved postings, so the figures are reproducible:

    stats = compute_stats(postings, skill_results, currency="INR", now=...)
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Iterable, Optional

from . import config
from .schemas import (
    ADZUNA_COUNTRIES,
    CountItem,
    DemandStats,
    Fact,
    HiringOutlook,
    MarketStats,
    Posting,
    PostingSkills,
    SalaryBand,
    SalaryStats,
    SkillStats,
)
from .skills import canonicalise_list

# ------------------------------------------------------------------ relevance & dedupe
_STOP = {"and", "or", "the", "of", "a", "an", "in", "for", "with", "to", "at", "-", "&", "i", "ii", "iii", "iv"}
_SENIORITY_WORDS = {"senior", "sr", "junior", "jr", "lead", "principal", "staff", "head", "chief", "intern", "trainee",
                    "graduate", "entry", "level", "associate", "mid", "experienced", "fresher"}


def _stem(t: str) -> str:
    """Very light plural stemming so "Analysts" matches "Analyst"."""
    return t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t


def title_tokens(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9+#.]+", text.lower())
    return [_stem(t.strip(".")) for t in toks if t.strip(".") and t not in _STOP]


def core_tokens(text: str) -> list[str]:
    return [t for t in title_tokens(text) if t not in _SENIORITY_WORDS]


def is_relevant(title: str, role: str, variants: Iterable[str] = ()) -> bool:
    """A posting is relevant if its title contains every core token of the role or of
    any searched title variant (seniority words ignored, light stemming).

    "Senior Data Analyst" matches "Data Analyst"; "Business Analyst" does not, unless
    "Business Analyst" itself was one of the planned title variants.
    """
    t = set(title_tokens(title))
    for phrase in [role, *variants]:
        core = core_tokens(phrase)
        if core and all(c in t for c in core):
            return True
    return False


def _norm_key(s: str) -> str:
    return " ".join(core_tokens(s)) or s.lower().strip()


def dedupe(postings: Iterable[Posting]) -> tuple[list[Posting], int]:
    """Dedupe on Adzuna id, then on company + normalised title + normalised location."""
    by_id: dict[str, Posting] = {}
    for p in postings:
        by_id.setdefault(p.id, p)
    seen: set[tuple[str, str, str]] = set()
    out = []
    for p in by_id.values():
        loc = (p.location.split(",")[0] if p.location else "").lower().strip()
        key = (p.company.lower().strip(), _norm_key(p.title) + "|" + " ".join(title_tokens(p.title)), loc)
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out, (sum(1 for _ in by_id) - len(out))


# ------------------------------------------------------------------ salary normalisation
# Approximate FX rates to USD (Dec 2026 ballpark). Used only when the user asks for a
# currency different from the one Adzuna reports in; the conversion is flagged.
FX_TO_USD = {
    "USD": 1.0, "INR": 0.0118, "GBP": 1.26, "EUR": 1.07, "CAD": 0.73, "AUD": 0.65, "NZD": 0.59, "SGD": 0.74,
    "CHF": 1.13, "PLN": 0.25, "BRL": 0.19, "MXN": 0.055, "ZAR": 0.054,
}

# value thresholds (in local currency) separating hourly / daily / monthly / annual figures
_PERIOD_THRESHOLDS = {
    # currency: (hourly below, daily below, monthly below); otherwise annual
    "INR": (2_000, 15_000, 250_000),
    "default": (250, 1_500, 12_000),
}
_TEXT_HINTS = [
    ("hourly", re.compile(r"(per hour|/\s?h(ou)?r\b|an hour|hourly|p/h\b|ph\b)", re.I)),
    ("daily", re.compile(r"(per day|/\s?day\b|a day\b|daily rate|day rate|p/d\b|pd\b)", re.I)),
    ("monthly", re.compile(r"(per month|/\s?month|a month\b|monthly|p\.?m\.?\b)", re.I)),
    ("annual", re.compile(r"(per annum|per year|/\s?year|annual|p\.?a\.?\b|lpa\b|lakhs? per annum|ctc)", re.I)),
]
PERIOD_MULTIPLIER = {"hourly": config.HOURS_PER_YEAR, "daily": config.DAYS_PER_YEAR,
                     "monthly": config.MONTHS_PER_YEAR, "annual": 1}


def infer_period(value: float, currency: str, text: str = "") -> str:
    """Infer the pay period of a salary figure from text hints, then from its magnitude."""
    hinted = [name for name, pat in _TEXT_HINTS if pat.search(text or "")]
    h, d, m = _PERIOD_THRESHOLDS.get(currency, _PERIOD_THRESHOLDS["default"])
    by_value = "hourly" if value < h else "daily" if value < d else "monthly" if value < m else "annual"
    if len(hinted) == 1:
        # trust a text hint unless the magnitude makes it absurd (e.g. "per hour" next to 90,000)
        hint = hinted[0]
        if hint == "annual" or by_value != "annual":
            return hint
    return by_value


def convert_currency(amount: float, src: str, dst: str) -> float:
    if src == dst:
        return amount
    return amount * FX_TO_USD[src] / FX_TO_USD[dst]


def posting_annual_salary(p: Posting, out_currency: str) -> Optional[tuple[float, str]]:
    """Annualised midpoint salary of a posting in ``out_currency``, plus the detected period."""
    if not p.has_salary:
        return None
    lo = p.salary_min or p.salary_max
    hi = p.salary_max or p.salary_min
    mid = (lo + hi) / 2
    src = ADZUNA_COUNTRIES.get(p.country_code, out_currency)
    period = infer_period(mid, src, f"{p.title} {p.description}")
    annual = mid * PERIOD_MULTIPLIER[period]
    if src in FX_TO_USD and out_currency in FX_TO_USD:
        annual = convert_currency(annual, src, out_currency)
    return annual, period


def quartiles(values: list[float]) -> tuple[float, float, float]:
    """P25, median, P75 (inclusive method, so a single value returns itself)."""
    v = sorted(values)
    if len(v) == 1:
        return v[0], v[0], v[0]
    q = statistics.quantiles(v, n=4, method="inclusive")
    return q[0], q[1], q[2]


# ------------------------------------------------------------------ classifiers
def seniority_of(title: str) -> str:
    t = title.lower()
    if re.search(r"\b(intern|trainee|graduate|junior|jr\.?|entry[- ]level|fresher|associate)\b", t):
        return "junior"
    if re.search(r"\b(lead|principal|staff|head|director|chief|vp)\b", t):
        return "lead+"
    if re.search(r"\b(senior|sr\.?|iii|experienced)\b", t):
        return "senior"
    return "mid / unspecified"


def work_mode_of(p: Posting) -> str:
    text = f"{p.title} {p.description}".lower()
    if "hybrid" in text:
        return "hybrid"
    if re.search(r"\bremote\b|work from home|\bwfh\b", text):
        return "remote"
    return "on-site / not stated"


def recency_bucket(created: Optional[datetime], now: datetime) -> str:
    if created is None:
        return "unknown"
    days = (now - created).total_seconds() / 86400
    if days <= 7:
        return "last_7_days"
    if days <= 14:
        return "8_14_days"
    if days <= 30:
        return "15_30_days"
    return "older"


# ------------------------------------------------------------------ stats
def _count_items(groups: dict[str, list[str]], n: int, top: int) -> list[CountItem]:
    ranked = sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]
    return [CountItem(name=k, count=len(ids), share=round(len(ids) / n, 3) if n else 0.0, evidence_ids=ids) for k, ids in ranked]


def compute_stats(postings: list[Posting], skill_results: list[PostingSkills], currency: str,
                  now: Optional[datetime] = None, batches: int = 0) -> MarketStats:
    now = now or datetime.now(timezone.utc)
    n = len(postings)
    ids = {p.id for p in postings}

    employers: dict[str, list[str]] = defaultdict(list)
    titles: dict[str, list[str]] = defaultdict(list)
    recency: Counter = Counter({k: 0 for k in ["last_7_days", "8_14_days", "15_30_days", "older", "unknown"]})
    for p in postings:
        employers[p.company].append(p.id)
        titles[re.sub(r"\s+", " ", p.title).strip()].append(p.id)
        recency[recency_bucket(p.created, now)] += 1
    top_emp = _count_items(employers, n, 8)
    known_emp = {k: v for k, v in employers.items() if k.lower() != "unknown"}
    top5 = sum(len(v) for _, v in sorted(known_emp.items(), key=lambda kv: -len(kv[1]))[:5])
    demand = DemandStats(
        postings_analysed=n,
        posting_ids=[p.id for p in postings],
        distinct_employers=len(known_emp),
        recency=dict(recency),
        share_last_14_days=round((recency["last_7_days"] + recency["8_14_days"]) / n, 3) if n else 0.0,
        top_employers=top_emp,
        top5_employer_share=round(top5 / n, 3) if n else 0.0,
        top_titles=_count_items(titles, n, 6),
        seniority_mix=dict(Counter(seniority_of(p.title) for p in postings)),
        work_mode_mix=dict(Counter(work_mode_of(p) for p in postings)),
        contract_time_mix=dict(Counter(p.contract_time or "not stated" for p in postings)),
    )

    # salary: disclosed and Adzuna-predicted kept strictly apart
    disclosed, predicted = [], []
    d_ids, p_ids = [], []
    periods: Counter = Counter()
    for p in postings:
        res = posting_annual_salary(p, currency)
        if res is None:
            continue
        value, period = res
        if p.salary_is_predicted:
            predicted.append(value)
            p_ids.append(p.id)
        else:
            disclosed.append(value)
            d_ids.append(p.id)
            periods[period] += 1
    sal = SalaryStats(
        currency=currency,
        disclosed_count=len(disclosed),
        predicted_count=len(predicted),
        missing_count=n - len(disclosed) - len(predicted),
        disclosure_share=round(len(disclosed) / n, 3) if n else 0.0,
        evidence_ids=d_ids,
        predicted_evidence_ids=p_ids,
        periods_detected=dict(periods),
    )
    if disclosed:
        p25, med, p75 = quartiles(disclosed)
        sal.p25, sal.median, sal.p75 = round(p25), round(med), round(p75)
        sal.min, sal.max = round(min(disclosed)), round(max(disclosed))
        sal.dispersion = round((p75 - p25) / med, 3) if med else None
    if predicted:
        p25, med, p75 = quartiles(predicted)
        sal.predicted_p25, sal.predicted_median, sal.predicted_p75 = round(p25), round(med), round(p75)
    src_currencies = {ADZUNA_COUNTRIES.get(p.country_code) for p in postings if p.has_salary} - {None}
    if src_currencies and src_currencies != {currency}:
        sal.fx_note = (f"Converted from {', '.join(sorted(src_currencies))} to {currency} at fixed approximate rates "
                       f"({', '.join(f'1 {c} = {convert_currency(1, c, currency):.4g} {currency}' for c in sorted(src_currencies))}).")

    # skills: canonicalise, count once per posting, only for analysed postings
    skill_map: dict[str, list[str]] = defaultdict(list)
    with_skills = 0
    for ps in skill_results:
        if ps.posting_id not in ids:
            continue
        canon = canonicalise_list(ps.skills)
        if canon:
            with_skills += 1
        for s in canon:
            skill_map[s].append(ps.posting_id)
    # if a posting appears in two batches (should not happen) count it once
    skill_map = {k: sorted(set(v)) for k, v in skill_map.items()}
    skills = SkillStats(postings_with_skills=with_skills, top_skills=_count_items(skill_map, n, 12))
    return MarketStats(demand=demand, salary=sal, skills=skills, batches=batches)


# ------------------------------------------------------------------ confidence
def confidence_for(count: int, mixed: bool = False) -> tuple[str, str]:
    """Confidence rule (documented in README):
    High   = >= 30 supporting postings and a consistent signal
    Medium = 10-29 postings, or >= 30 with a mixed signal
    Low    = < 10 postings, or 10-29 with a mixed signal
    """
    if count >= config.CONF_HIGH_MIN:
        return ("Medium", f"{count} postings but the signal is mixed") if mixed else ("High", f"{count} postings, consistent signal")
    if count >= config.CONF_MEDIUM_MIN:
        return ("Low", f"only {count} postings and a mixed signal") if mixed else ("Medium", f"{count} postings (10-29 band)")
    return "Low", f"only {count} postings; directional"


def fmt_money(v: float | None, currency: str) -> str:
    if v is None:
        return "n/a"
    return f"{currency} {v:,.0f}"


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def build_facts(stats: MarketStats, role: str, location: str, max_days_old: int, retries_used: int) -> list[Fact]:
    """Turn computed stats into evidence-backed facts with confidence tags."""
    d, s, k = stats.demand, stats.salary, stats.skills
    n = d.postings_analysed
    facts: list[Fact] = []
    if n == 0:
        return facts
    all_ids = sorted({i for item in d.top_employers for i in item.evidence_ids} | set(s.evidence_ids) | set(s.predicted_evidence_ids)
                     | {i for t in d.top_titles for i in t.evidence_ids})

    def add(fid, dim, statement, count, ids, mixed=False, conf_override=None, meaning=""):
        conf, why = confidence_for(count, mixed)
        if conf_override:
            conf, why = conf_override
        facts.append(Fact(fact_id=fid, dimension=dim, statement=statement, posting_count=count,
                          evidence_ids=ids, confidence=conf, confidence_reason=why, meaning=meaning,
                          headline=_headline(fid, stats)))

    # NB: evidence for whole-sample facts = every analysed posting id
    sample_ids = stats_sample_ids(stats) or all_ids
    broaden = f" after {retries_used} broadening round{'s' if retries_used != 1 else ''}" if retries_used else ""
    add("demand_volume", "demand",
        f"{n} relevant postings for {role} in {location or 'the searched area'} (last {max_days_old} days){broaden}, "
        f"from {d.distinct_employers} distinct employers.", n, sample_ids,
        meaning=_meaning_volume(n))
    recent = d.recency.get("last_7_days", 0) + d.recency.get("8_14_days", 0)
    add("demand_recency", "demand",
        f"{recent} of {n} postings ({_pct(d.share_last_14_days)}) were posted in the last 14 days.", n, sample_ids,
        meaning=_meaning_recency(d.share_last_14_days))
    named = [e for e in d.top_employers if e.name.lower() != "unknown"][:3]
    if named:
        emp_ids = sorted({i for e in named for i in e.evidence_ids})
        lead = ", ".join(f"{e.name} ({e.count})" for e in named)
        add("top_employers", "demand",
            f"Top hiring employers: {lead}; the top 5 employers account for {_pct(d.top5_employer_share)} of postings.",
            len(emp_ids), emp_ids, meaning=_meaning_employers(d.top5_employer_share))
    senior = d.seniority_mix.get("senior", 0) + d.seniority_mix.get("lead+", 0)
    junior = d.seniority_mix.get("junior", 0)
    add("seniority_mix", "demand",
        f"{senior} of {n} postings ({_pct(senior / n)}) are senior or lead level; {junior} ({_pct(junior / n)}) are junior.",
        n, sample_ids, meaning=_meaning_seniority(senior / n, junior / n))
    remote = d.work_mode_mix.get("remote", 0)
    hybrid = d.work_mode_mix.get("hybrid", 0)
    if remote + hybrid >= 3:
        add("work_mode", "demand",
            f"{remote} postings ({_pct(remote / n)}) mention remote work and {hybrid} ({_pct(hybrid / n)}) mention hybrid.",
            n, sample_ids, meaning=_meaning_work_mode((remote + hybrid) / n))

    if s.disclosed_count >= config.MIN_DISCLOSED_FOR_BAND and s.median is not None:
        norm = {p: c for p, c in s.periods_detected.items() if p != "annual"}
        norm_txt = (" (" + ", ".join(f"{c} {p}" for p, c in norm.items()) + " figures annualised)") if norm else ""
        add("pay_range", "pay",
            f"Employer-disclosed pay across {s.disclosed_count} postings: median {fmt_money(s.median, s.currency)} per year, "
            f"middle 50% {fmt_money(s.p25, s.currency)} to {fmt_money(s.p75, s.currency)}{norm_txt}.",
            s.disclosed_count, s.evidence_ids, mixed=(s.dispersion or 0) > config.SALARY_DISPERSION_MIXED,
            meaning=_meaning_pay(s.p25, s.median, s.currency, (s.dispersion or 0) > config.SALARY_DISPERSION_MIXED))
    add("pay_disclosure", "pay",
        f"{s.disclosed_count} of {n} postings ({_pct(s.disclosure_share)}) disclose pay; {s.predicted_count} more carry "
        f"Adzuna model-estimated salaries, which are reported separately.", n, sample_ids,
        meaning=_meaning_disclosure(s.disclosure_share))
    if s.predicted_count >= config.MIN_DISCLOSED_FOR_BAND and s.predicted_median is not None:
        conf, why = confidence_for(s.predicted_count)
        if conf == "High":
            conf, why = "Medium", f"{s.predicted_count} postings, but these are model estimates, not employer-stated pay"
        add("pay_predicted", "pay",
            f"Adzuna's estimated salaries ({s.predicted_count} postings, not employer-stated) have a median of "
            f"{fmt_money(s.predicted_median, s.currency)} per year (middle 50% {fmt_money(s.predicted_p25, s.currency)} to "
            f"{fmt_money(s.predicted_p75, s.currency)}).", s.predicted_count, s.predicted_evidence_ids, conf_override=(conf, why),
            meaning="These are Adzuna's estimates, not real offers; use them only as a rough cross-check.")

    if k.top_skills:
        top = k.top_skills[:5]
        sk_ids = sorted({i for item in top for i in item.evidence_ids})
        lead = ", ".join(f"{t.name} ({t.count} of {n}, {_pct(t.share)})" for t in top)
        mixed = top[0].share < 0.2  # no skill appears in even a fifth of postings
        add("top_skills", "skills", f"Most-requested skills, counted once per posting: {lead}.", len(sk_ids), sk_ids, mixed=mixed,
            meaning=("No single skill dominates, so requirements vary a lot between employers; list only the few you truly need."
                     if mixed else "Lead the job description with these skills: they are what employers ask for most often."))
        t0 = top[0]
        add("lead_skill", "skills", f"{t0.name} is the most requested skill, named in {t0.count} of {n} postings ({_pct(t0.share)}).",
            t0.count, t0.evidence_ids, meaning=f"Treat {t0.name} as the must-have and make it the first requirement in the ad.")
    return facts


# ------------------------------------------------------- plain-English headlines and meanings (rule-based)
def _headline(fid: str, stats: MarketStats) -> str:
    d, s, k = stats.demand, stats.salary, stats.skills
    n = max(d.postings_analysed, 1)
    senior = (d.seniority_mix.get("senior", 0) + d.seniority_mix.get("lead+", 0)) / n
    junior = d.seniority_mix.get("junior", 0) / n
    flex = (d.work_mode_mix.get("remote", 0) + d.work_mode_mix.get("hybrid", 0)) / n
    top = k.top_skills[0].name if k.top_skills else "One skill"
    return {
        "demand_volume": ("Plenty of open roles" if n >= 30 else "Some open roles" if n >= 10 else "Very few open roles"),
        "demand_recency": ("Hiring is happening right now" if d.share_last_14_days >= .6
                           else "Steady hiring" if d.share_last_14_days >= .3 else "Hiring has slowed"),
        "top_employers": ("A few employers dominate" if d.top5_employer_share >= .4 else "No single employer dominates"),
        "seniority_mix": ("Mostly senior openings" if senior >= .4 else "Many junior openings" if junior >= .3
                          else "Mostly mid-level openings"),
        "work_mode": ("Flexible work is common" if flex >= .3 else "Mostly on-site roles"),
        "pay_range": (f"Offer at least {fmt_short(s.p25, s.currency)} to compete" if s.p25 else "What the market pays"),
        "pay_disclosure": ("Most employers hide the salary" if s.disclosure_share < .4 else "Showing pay is the norm"),
        "pay_predicted": "Adzuna's salary estimates",
        "top_skills": "The skills employers ask for most",
        "lead_skill": f"{top} is the must-have skill",
    }.get(fid, "")


def fmt_short(v: float | None, currency: str) -> str:
    """Compact money for headlines: INR in lakh / crore, others in k / M (e.g. ₹7.7 L, $145k)."""
    if v is None:
        return "n/a"
    sym = {"INR": "₹", "USD": "$", "GBP": "£", "EUR": "€", "AUD": "A$", "CAD": "C$", "SGD": "S$", "NZD": "NZ$"}.get(currency, currency + " ")
    if currency == "INR":
        return f"{sym}{v / 1e7:.1f} Cr" if v >= 1e7 else f"{sym}{v / 1e5:.1f} L".replace(".0 L", " L")
    if v >= 1e6:
        return f"{sym}{v / 1e6:.1f}M"
    return f"{sym}{round(v / 1e3):,}k" if v >= 1e3 else f"{sym}{v:,.0f}"
def _meaning_volume(n: int) -> str:
    if n >= 100:
        return "A large, active market: many similar ads compete for the same candidates, so yours needs to stand out."
    if n >= 30:
        return "Healthy demand: candidates have several options, so a clear ad and competitive pay matter."
    if n >= 10:
        return "A modest market: fewer competing ads, but also a smaller pool of people with this exact title."
    return "Very few openings: treat the figures as directional and expect a narrow candidate pool."


def _meaning_recency(share: float) -> str:
    if share >= 0.6:
        return "Most openings are fresh, so employers are hiring for this right now; good candidates will move quickly."
    if share >= 0.3:
        return "Hiring is steady rather than spiking."
    return "Few new postings lately: demand may be cooling, or these roles stay open a long time."


def _meaning_employers(top5_share: float) -> str:
    if top5_share >= 0.4:
        return "A few big employers dominate, so you compete with their brands and pay for the same people."
    return "Demand is spread across many employers, so no single competitor sets the market."


def _meaning_seniority(senior: float, junior: float) -> str:
    if senior >= 0.4:
        return "Mostly senior openings: experienced people are in demand and will expect premium pay."
    if junior >= 0.3:
        return "Many junior openings: entry-level candidates are usually easier to find."
    return "Most openings are mid-level, so the core of the market is people with a few years of experience."


def _meaning_work_mode(flex: float) -> str:
    if flex >= 0.3:
        return "Flexible work is common here; an on-site-only role may need better pay to compete."
    return "Most roles are on-site, so on-site work is the norm for this market."


def _meaning_pay(p25, median, currency: str, mixed: bool) -> str:
    out = (f"To be competitive, offer at least about {fmt_short(p25, currency)} a year; "
           f"the middle of the market, {fmt_short(median, currency)}, is a safe target.")
    if mixed:
        out += " Pay varies a lot between postings, so compare with roles of the same seniority before quoting."
    return out


def _meaning_disclosure(share: float) -> str:
    if share < 0.4:
        return "Most employers hide pay, so showing a salary range in your ad will make it stand out."
    return "Showing pay is common here; an ad without a salary will look weaker."


def stats_sample_ids(stats: MarketStats) -> list[str]:
    return list(stats.demand.posting_ids)


# ------------------------------------------------------------------ recommendation & outlook
def salary_band(stats: MarketStats) -> tuple[Optional[SalaryBand], str]:
    s = stats.salary
    if s.disclosed_count >= config.MIN_DISCLOSED_FOR_BAND and s.p25 is not None:
        return SalaryBand(min=s.p25, max=s.p75, currency=s.currency, basis="disclosed", sample_size=s.disclosed_count), \
            f"P25-P75 of {s.disclosed_count} employer-disclosed salaries, annualised in {s.currency}."
    if s.predicted_count >= config.MIN_DISCLOSED_FOR_BAND and s.predicted_p25 is not None:
        return SalaryBand(min=s.predicted_p25, max=s.predicted_p75, currency=s.currency, basis="predicted",
                          sample_size=s.predicted_count), \
            (f"Only {s.disclosed_count} employer-disclosed salaries; band uses P25-P75 of {s.predicted_count} Adzuna "
             f"model estimates. Validate before quoting to a client.")
    return None, (f"Insufficient pay data: {s.disclosed_count} disclosed and {s.predicted_count} estimated salaries "
                  f"(need at least {config.MIN_DISCLOSED_FOR_BAND}).")


def hiring_outlook(stats: Optional[MarketStats], relevant: int, retries_used: int, fatal_error: Optional[str] = None) -> HiringOutlook:
    """Deterministic outlook rule (documented in README). The LLM only rewrites ``reason``.

    Market-pressure score, 0-100:
      volume      0-25  25 * log10(N+1) / log10(301)          more open roles = more competition
      employers   0-20  20 * log10(E+1) / log10(101)          many distinct employers chasing the profile
      recency     0-20  20 * share posted in the last 14 days  active, current hiring
      seniority   0-20  min(20, 40 * senior/lead share)        senior talent is scarcer
      pay         0-15  15 * pay-disclosure share              employers advertising pay to compete
    Rating: < 35 Favourable, 35-71 Competitive, >= 72 Hard to fill.
    Override: fewer than 10 relevant postings = thin market -> Hard to fill (scarcity), Low confidence.
    """
    if not stats or relevant == 0:
        why = fatal_error or (f"no relevant postings found after {retries_used} broadening round(s)")
        return HiringOutlook(rating="Hard to fill", score=0,
                             reason=f"Insufficient data: {why}. Treat as a niche search and validate with other sources.",
                             signals={"postings": 0, "rule": "zero-postings override"})
    d, s = stats.demand, stats.salary
    n, e = d.postings_analysed, d.distinct_employers
    senior_share = (d.seniority_mix.get("senior", 0) + d.seniority_mix.get("lead+", 0)) / n
    parts = {
        "volume": 25 * math.log10(n + 1) / math.log10(301),
        "employers": 20 * math.log10(e + 1) / math.log10(101),
        "recency": 20 * d.share_last_14_days,
        "seniority": min(20.0, 40 * senior_share),
        "pay_transparency": 15 * s.disclosure_share,
    }
    parts = {k: round(min(v, {"volume": 25, "employers": 20}.get(k, v)), 1) for k, v in parts.items()}
    score = int(round(sum(parts.values())))
    if n < config.THIN_MARKET_POSTINGS:
        rating, rule = "Hard to fill", f"thin-market override (< {config.THIN_MARKET_POSTINGS} postings)"
    elif score >= config.OUTLOOK_COMPETITIVE_MAX:
        rating, rule = "Hard to fill", f"score >= {config.OUTLOOK_COMPETITIVE_MAX}"
    elif score >= config.OUTLOOK_FAVOURABLE_MAX:
        rating, rule = "Competitive", f"{config.OUTLOOK_FAVOURABLE_MAX} <= score < {config.OUTLOOK_COMPETITIVE_MAX}"
    else:
        rating, rule = "Favourable", f"score < {config.OUTLOOK_FAVOURABLE_MAX}"
    reason = (f"{n} postings from {e} employers, {round(d.share_last_14_days * 100)}% posted in the last 14 days, "
              f"{round(senior_share * 100)}% senior/lead, {round(s.disclosure_share * 100)}% disclose pay (pressure score {score}/100).")
    signals: dict = {"postings": n, "distinct_employers": e, "share_last_14_days": d.share_last_14_days,
                     "senior_share": round(senior_share, 3), "disclosure_share": s.disclosure_share, "rule": rule}
    signals.update({f"score_{k}": v for k, v in parts.items()})
    return HiringOutlook(rating=rating, reason=reason, score=score, signals=signals)
