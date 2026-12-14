"""Every Pydantic model the agent uses.

Designed backwards from the output (``MarketBrief``). Field descriptions double as
instructions for the LLM when a model is used with ``with_structured_output``.

Two kinds of models live here:
* LLM-facing models (``HiringRequest``, ``ClarityCheck``, ``SearchPlan``, ``BroadenPlan``,
  ``SkillBatch``, ``BriefDraft``): the model fills these in.
* Code-facing models (``Posting``, ``MarketStats``, ``Fact``, ``MarketBrief`` ...): built by
  Python only, so every number in them is computed, never generated.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Confidence = Literal["High", "Medium", "Low"]
Dimension = Literal["demand", "pay", "skills"]
OutlookRating = Literal["Favourable", "Competitive", "Hard to fill"]
WorkMode = Literal["onsite", "remote", "hybrid", "any"]

# Countries the Adzuna API serves, mapped to the currency it reports salaries in.
ADZUNA_COUNTRIES: dict[str, str] = {
    "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD", "ch": "CHF",
    "de": "EUR", "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR", "it": "EUR",
    "mx": "MXN", "nl": "EUR", "nz": "NZD", "pl": "PLN", "sg": "SGD", "us": "USD",
    "za": "ZAR",
}
CountryCode = Literal[
    "at", "au", "be", "br", "ca", "ch", "de", "es", "fr", "gb", "in", "it",
    "mx", "nl", "nz", "pl", "sg", "us", "za",
]


# =============================================================== request & clarification
class HiringRequest(BaseModel):
    """The normalised hiring request. Written by ``intake``; refined by ``check_clarity``."""

    role: str = Field(description="Job role exactly as the user means it, e.g. 'Data Analyst' or 'Software Engineer'.")
    location: str = Field(description="Where to hire, e.g. 'Bangalore' or 'Austin, Texas'. Empty string if not given.")
    seniority: Optional[str] = Field(default=None, description="Seniority if stated: junior, mid, senior, lead, etc. Null if unknown.")
    work_mode: Optional[WorkMode] = Field(default=None, description="onsite, remote, hybrid, or any. Null if not stated.")
    currency: Optional[str] = Field(default=None, description="ISO currency code the user wants pay reported in (e.g. INR, USD). Null if not stated.")
    country_code: Optional[CountryCode] = Field(default=None, description="Two-letter Adzuna country code for the location (in, us, gb, ...). Null if unknown.")
    details: Optional[str] = Field(default=None, description="Any other detail the user gave (industry, must-have skills...).")


class ClarifyingQuestion(BaseModel):
    field: Literal["role", "location", "seniority", "work_mode", "currency", "other"] = Field(
        description="Which request field this question resolves.")
    question: str = Field(description="One short, targeted question for the user.")
    why: str = Field(description="One line on why the answer changes the search (shown to the user).")
    options: list[str] = Field(default_factory=list, description="2-4 suggested answers, if natural. May be empty.")


class ClarityCheck(BaseModel):
    """Output of the ``check_clarity`` LLM call. Drives the first routing decision."""

    is_clear: bool = Field(description="True if a recruiter could run a precise job search right now without guessing the role family or the search area.")
    missing_fields: list[str] = Field(default_factory=list, description="Request fields that are ambiguous or missing.")
    questions: list[ClarifyingQuestion] = Field(default_factory=list, max_length=3, description="1-3 targeted questions when not clear; empty when clear.")
    reasoning: str = Field(description="One or two sentences explaining the judgement.")
    refined_request: HiringRequest = Field(description="The request with every clarification answer merged in and fields normalised (proper-case role, country_code set when inferable).")
    assumptions_if_proceeding: list[str] = Field(default_factory=list, description="Defaults you would assume if the user cannot clarify further, e.g. 'Assumed software engineering'.")


# =============================================================== search
class SearchPlan(BaseModel):
    """What to fetch. Written by ``plan_search``; widened by ``broaden_search``."""

    title_variants: list[str] = Field(min_length=1, max_length=6, description="1-6 job-title search phrases employers actually use for this role, most common first.")
    location: str = Field(description="Adzuna 'where' value: a city, region or state. Empty string searches the whole country.")
    country_code: CountryCode = Field(description="Adzuna country code for the search.")
    max_days_old: int = Field(default=30, ge=1, le=180, description="Only postings newer than this many days.")
    target_postings: int = Field(default=100, ge=10, le=400, description="How many relevant postings to aim for.")
    rationale: str = Field(default="", description="One line on why these titles and this area.")

    @field_validator("title_variants")
    @classmethod
    def _dedupe(cls, v: list[str]) -> list[str]:
        seen, out = set(), []
        for t in v:
            k = t.strip().lower()
            if k and k not in seen:
                seen.add(k)
                out.append(t.strip())
        return out or v


class BroadenPlan(BaseModel):
    """LLM suggestion used by ``broaden_search``."""

    extra_title_variants: list[str] = Field(default_factory=list, max_length=4, description="Up to 4 additional synonymous job titles not already searched.")
    wider_location: str = Field(default="", description="A wider area that contains the current location (city -> state/region). Empty string = whole country.")
    reasoning: str = Field(default="", description="One line explaining the broadening.")


class Posting(BaseModel):
    """One normalised job posting (the evidence base). Built in code from Adzuna JSON."""

    id: str
    title: str
    company: str = "Unknown"
    location: str = ""
    area: list[str] = Field(default_factory=list)
    created: Optional[datetime] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_is_predicted: bool = False
    contract_time: Optional[str] = None
    contract_type: Optional[str] = None
    category: Optional[str] = None
    description: str = ""
    redirect_url: str = ""
    country_code: str = ""
    source_query: str = ""

    @property
    def has_salary(self) -> bool:
        return self.salary_min is not None or self.salary_max is not None


class SearchAttempt(BaseModel):
    """One tool call against the jobs API, logged into run notes."""

    round: int = Field(description="0 = initial fetch, 1-2 = broadening retries.")
    what: str
    where: str
    country: str
    max_days_old: int
    page: int
    results: int = 0
    total_available: Optional[int] = None
    error: Optional[str] = None
    fatal: bool = False


# =============================================================== skills
class PostingSkills(BaseModel):
    posting_id: str = Field(description="The id of the posting, copied exactly.")
    skills: list[str] = Field(default_factory=list, description="Concrete skills, tools, languages or certifications the posting asks for. Short names, no soft-skill filler unless explicit.")


class SkillBatch(BaseModel):
    """Output of one ``extract_skills`` LLM call over a batch of postings."""

    results: list[PostingSkills] = Field(description="One entry per posting in the batch.")


# =============================================================== computed statistics (code only)
class CountItem(BaseModel):
    name: str
    count: int
    share: float = Field(description="count / postings analysed, 0-1")
    evidence_ids: list[str] = Field(default_factory=list)


class DemandStats(BaseModel):
    postings_analysed: int
    posting_ids: list[str] = Field(default_factory=list, description="Ids of every analysed posting.")
    distinct_employers: int
    recency: dict[str, int] = Field(description="Counts per bucket: last_7_days, 8_14_days, 15_30_days, older, unknown")
    share_last_14_days: float
    top_employers: list[CountItem]
    top5_employer_share: float
    top_titles: list[CountItem]
    seniority_mix: dict[str, int]
    work_mode_mix: dict[str, int]
    contract_time_mix: dict[str, int]


class SalaryStats(BaseModel):
    currency: str
    period: Literal["annual"] = "annual"
    disclosed_count: int
    predicted_count: int
    missing_count: int
    disclosure_share: float = Field(description="Employer-disclosed salaries / postings analysed (Adzuna predictions excluded).")
    median: Optional[float] = None
    p25: Optional[float] = None
    p75: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    dispersion: Optional[float] = Field(default=None, description="(p75 - p25) / median")
    evidence_ids: list[str] = Field(default_factory=list)
    predicted_median: Optional[float] = None
    predicted_p25: Optional[float] = None
    predicted_p75: Optional[float] = None
    predicted_evidence_ids: list[str] = Field(default_factory=list)
    periods_detected: dict[str, int] = Field(default_factory=dict, description="How many disclosed salaries were hourly/daily/monthly/annual before normalising.")
    fx_note: Optional[str] = None


class SkillStats(BaseModel):
    postings_with_skills: int
    top_skills: list[CountItem]


class MarketStats(BaseModel):
    """Every number the brief may use. Written by ``analyse`` (pure Python)."""

    demand: DemandStats
    salary: SalaryStats
    skills: SkillStats
    batches: int = 0


class Fact(BaseModel):
    """A computed, evidence-backed finding the LLM may phrase as an insight."""

    fact_id: str
    dimension: Dimension
    statement: str = Field(description="Plain factual statement with the computed numbers.")
    posting_count: int
    evidence_ids: list[str]
    confidence: Confidence
    confidence_reason: str
    meaning: str = Field(default="", description="Plain-English 'what this means for hiring', written by a rule from the same numbers.")
    headline: str = Field(default="", description="Short plain-English headline for the finding, written by a rule.")


# =============================================================== brief (LLM draft + final)
class InsightDraft(BaseModel):
    fact_id: str = Field(description="The id of the fact this insight is based on. Must be one of the provided fact ids.")
    text: str = Field(description="One specific sentence for a hiring client. Use ONLY numbers that appear in that fact's statement.")


class BriefDraft(BaseModel):
    """What the ``write_brief`` LLM call writes. Code attaches counts, evidence and confidence."""

    summary: str = Field(description="2-3 sentences on the market for this role and location, citing only provided numbers.")
    insights: list[InsightDraft] = Field(min_length=1, max_length=8, description="3-7 insights, each tied to one fact id, covering demand, pay and skills where facts exist.")
    recommended_job_title: str = Field(description="The job title to advertise under, chosen from the most common real titles provided.")
    outlook_reason: str = Field(description="One line explaining the given hiring outlook rating using the given signals. Do not change the rating.")


class Insight(BaseModel):
    text: str
    dimension: Dimension
    confidence: Confidence
    posting_count: int = Field(description="Number of postings behind this insight.")
    evidence_ids: list[str] = Field(description="Adzuna ids of the postings behind this insight.")
    meaning: str = Field(default="", description="What this means for hiring, in plain words (rule-based, no new numbers).")
    headline: str = Field(default="", description="Short plain-English headline (rule-based).")


class SalaryBand(BaseModel):
    min: float
    max: float
    currency: str
    period: Literal["annual"] = "annual"
    basis: Literal["disclosed", "predicted"] = Field(description="disclosed = employer-stated pay (P25-P75); predicted = Adzuna model estimates only.")
    sample_size: int
    median: Optional[float] = Field(default=None, description="P50 of the same salaries.")


class SkillShare(BaseModel):
    name: str
    count: int = Field(description="Postings that ask for this skill (counted once per posting).")
    share: float = Field(description="count / postings analysed, 0-1")


class Recommendation(BaseModel):
    job_title: str
    salary_band: Optional[SalaryBand] = Field(default=None, description="Null when there is not enough pay data.")
    salary_note: str = ""
    top_skills: list[str] = Field(default_factory=list, max_length=5)
    skill_shares: list[SkillShare] = Field(default_factory=list, max_length=5, description="Same skills with their counts.")


class HiringOutlook(BaseModel):
    rating: OutlookRating
    reason: str
    score: int = Field(description="Deterministic market-pressure score 0-100 (see README).")
    signals: dict[str, float | int | str] = Field(default_factory=dict)


class QA(BaseModel):
    question: str
    answer: str


class RunNotes(BaseModel):
    questions_and_answers: list[QA] = Field(default_factory=list)
    plan_review: Optional[str] = None
    postings_fetched: int = 0
    postings_after_dedupe: int = 0
    postings_analysed: int = 0
    distinct_employers: int = 0
    days_searched: int = 0
    search_attempts: list[SearchAttempt] = Field(default_factory=list)
    retries_used: int = 0
    batches: int = 0
    assumptions: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    data_source: str = "adzuna"


class SourcePosting(BaseModel):
    id: str
    title: str
    company: str
    location: str
    created: Optional[str] = None
    salary: Optional[str] = None
    url: str = ""


class MarketBrief(BaseModel):
    """Final structured output of the agent."""

    request: HiringRequest
    generated_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    summary: str
    insights: list[Insight]
    recommendations: Recommendation
    hiring_outlook: HiringOutlook
    run_notes: RunNotes
    sources: list[SourcePosting] = Field(default_factory=list, description="Top source postings (evidence appendix).")
