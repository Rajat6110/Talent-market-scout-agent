"""Builds and compiles the Talent Market Scout StateGraph.

    START -> intake -> check_clarity --(route_after_clarity)--> clarify -> check_clarity   [pause #1]
                                     \\-> plan_search -> approve_plan [optional pause #2] -> fetch_postings
    fetch_postings -> assess_coverage --(route_after_coverage)--> broaden_search -> fetch_postings  (max 2)
                                     \\-> Send(extract_skills) x K batches -> analyse -> write_brief -> END
                                     \\-> analyse (zero postings)
"""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.store.memory import InMemoryStore

from .config import ScoutContext
from .nodes.analysis import analyse, extract_skills
from .nodes.brief import write_brief
from .nodes.clarity import check_clarity, clarify, route_after_clarity
from .nodes.intake import intake
from .nodes.search import (approve_plan, assess_coverage, broaden_search, fetch_postings, plan_search,
                           route_after_coverage)
from .state import ScoutState


# Pydantic models stored in checkpoints, allow-listed for (de)serialisation.
CHECKPOINT_TYPES = [("scout.schemas", name) for name in (
    "HiringRequest", "ClarityCheck", "ClarifyingQuestion", "SearchPlan", "SearchAttempt", "Posting", "PostingSkills",
    "MarketStats", "DemandStats", "SalaryStats", "SkillStats", "CountItem", "Fact", "MarketBrief", "Insight",
    "Recommendation", "SalaryBand", "HiringOutlook", "RunNotes", "QA", "SourcePosting")]


def make_checkpointer() -> MemorySaver:
    return MemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=CHECKPOINT_TYPES))


def build_graph(checkpointer=None, store=None):
    g = StateGraph(ScoutState, context_schema=ScoutContext)
    g.add_node("intake", intake)
    g.add_node("check_clarity", check_clarity)
    g.add_node("clarify", clarify)
    g.add_node("plan_search", plan_search)
    g.add_node("approve_plan", approve_plan)
    g.add_node("fetch_postings", fetch_postings)
    g.add_node("assess_coverage", assess_coverage)
    g.add_node("broaden_search", broaden_search)
    g.add_node("extract_skills", extract_skills)
    g.add_node("analyse", analyse)
    g.add_node("write_brief", write_brief)

    g.add_edge(START, "intake")
    g.add_edge("intake", "check_clarity")
    g.add_conditional_edges("check_clarity", route_after_clarity, ["clarify", "plan_search"])
    g.add_edge("clarify", "check_clarity")
    g.add_edge("plan_search", "approve_plan")
    g.add_edge("approve_plan", "fetch_postings")
    g.add_edge("fetch_postings", "assess_coverage")
    g.add_conditional_edges("assess_coverage", route_after_coverage, ["broaden_search", "extract_skills", "analyse"])
    g.add_edge("broaden_search", "fetch_postings")
    g.add_edge("extract_skills", "analyse")
    g.add_edge("analyse", "write_brief")
    g.add_edge("write_brief", END)
    return g.compile(checkpointer=checkpointer or make_checkpointer(), store=store if store is not None else InMemoryStore())
