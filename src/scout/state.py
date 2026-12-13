"""The graph state: one TypedDict, documented field by field with the node that writes it.

List fields that several nodes (or parallel ``Send`` branches) append to use the
``operator.add`` reducer; everything else is last-write-wins.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from .schemas import (
    ClarityCheck,
    Fact,
    HiringRequest,
    MarketBrief,
    MarketStats,
    Posting,
    PostingSkills,
    SearchAttempt,
    SearchPlan,
)


class ScoutState(TypedDict, total=False):
    # ---- input -----------------------------------------------------------------------
    raw_request: Any
    """User input: free text ("Engineer, Texas") or a dict of HiringRequest fields. Set by the caller."""

    request_overrides: dict
    """Structured form fields (seniority, work_mode, currency) set by the caller; applied by intake."""

    # ---- request & clarification -------------------------------------------------------
    request: HiringRequest
    """Normalised hiring request. Written by intake; refined by check_clarity after answers."""
    currency_explicit: bool
    """True if the user (not a stored preference) chose the currency. Written by intake; read by write_brief."""
    clarity: ClarityCheck
    """Latest clarity verdict + questions. Written by check_clarity; read by route_after_clarity and clarify."""
    clarification_log: Annotated[list[dict], operator.add]
    """[{question, answer}] pairs. Appended by clarify; goes straight into run notes."""
    clarify_rounds: int
    """How many clarifying pauses have happened (cap: MAX_CLARIFY_ROUNDS). Written by clarify."""

    # ---- search -------------------------------------------------------------------------
    search_plan: SearchPlan
    """What to fetch. Written by plan_search, edited by approve_plan, widened by broaden_search."""
    plan_review: Optional[str]
    """Outcome of the optional plan-approval pause. Written by approve_plan."""
    messages: Annotated[list[AnyMessage], add_messages]
    """Tool-calling conversation (AIMessage tool_calls + ToolMessages). Written by fetch_postings."""
    search_attempts: Annotated[list[SearchAttempt], operator.add]
    """Every jobs-API call and its result count / error. Appended by fetch_postings."""
    raw_fetched: int
    """Postings returned by the API across all calls, before dedupe. Written by fetch_postings."""
    postings: list[Posting]
    """Deduped evidence base (all titles). Written by fetch_postings."""
    relevant_postings: list[Posting]
    """Postings whose title matches the role. Written by assess_coverage; the sample analysed."""
    coverage: dict
    """{relevant, target, min_required, enough, fatal_error}. Written by assess_coverage."""
    retry_count: int
    """Broadening rounds used (cap: MAX_BROADEN_RETRIES). Written by broaden_search."""

    # ---- analysis -------------------------------------------------------------------------
    skill_results: Annotated[list[PostingSkills], operator.add]
    """Per-posting skills, merged across parallel extract_skills batches (Send)."""
    batches: Annotated[list[int], operator.add]
    """Index of each completed skill batch. Appended by extract_skills."""
    stats: MarketStats
    """Every number the brief may use. Written by analyse (pure Python)."""
    facts: list[Fact]
    """Computed, evidence-backed findings with confidence tags. Written by analyse."""

    # ---- output ---------------------------------------------------------------------------
    brief: MarketBrief
    """Final structured brief. Written by write_brief."""
    brief_markdown: str
    """Markdown rendering of the brief. Written by write_brief."""

    # ---- cross-cutting ------------------------------------------------------------------------
    assumptions: Annotated[list[str], operator.add]
    """Assumptions made (defaults, normalisation, currency). Appended by any node."""
    warnings: Annotated[list[str], operator.add]
    """API failures, thin data, LLM fallbacks. Appended by any node."""
