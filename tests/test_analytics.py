"""Pure-Python analytics: every figure in a brief is reproducible from postings."""
from datetime import datetime, timedelta, timezone

import pytest

from scout.analytics import (build_facts, compute_stats, confidence_for, dedupe, hiring_outlook, infer_period,
                             is_relevant, quartiles, salary_band)
from scout.schemas import Posting, PostingSkills
from scout.skills import canonical, canonicalise_list, keyword_skills

NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def P(i, title="Data Analyst", company="Acme", smin=None, smax=None, predicted=False, days=1, cc="in", desc="", loc="Bangalore"):
    return Posting(id=str(i), title=title, company=company, location=loc, created=NOW - timedelta(days=days),
                   salary_min=smin, salary_max=smax, salary_is_predicted=predicted, country_code=cc, description=desc)


@pytest.mark.parametrize("title,ok", [("Senior Data Analyst", True), ("Data Analysts - SQL", True), ("Business Analyst", False),
                                      ("Data Scientist", False), ("Lead Data Analyst II", True)])
def test_relevance(title, ok):
    assert is_relevant(title, "Data Analyst") is ok


def test_relevance_accepts_planned_variants():
    assert is_relevant("BI Analyst", "Data Analyst", ["BI Analyst"])


def test_dedupe_by_id_then_company_title_location():
    ps = [P(1), P(1), P(2), P(3, company="Other"), P(4, title="Senior Data Analyst")]
    out, dropped = dedupe(ps)
    assert [p.id for p in out] == ["1", "3", "4"] and dropped == 1


@pytest.mark.parametrize("value,cur,text,period", [
    (45.5, "USD", "", "hourly"), (40, "USD", "Pay: $40 per hour", "hourly"), (500, "GBP", "£500 per day", "daily"),
    (45_000, "INR", "", "monthly"), (900_000, "INR", "", "annual"), (85_000, "USD", "", "annual"),
    (85_000, "USD", "paid per hour", "annual"),  # absurd hint ignored
])
def test_infer_period(value, cur, text, period):
    assert infer_period(value, cur, text) == period


def test_quartiles_match_hand_computation():
    assert quartiles([10, 20, 30, 40, 50]) == (20, 30, 40)
    assert quartiles([7]) == (7, 7, 7)


def test_salary_stats_keep_disclosed_and_predicted_apart_and_normalise():
    ps = [P(1, smin=600_000, smax=800_000), P(2, smin=50_000, smax=50_000),  # monthly -> 600k
          P(3, smin=1_000_000, smax=1_200_000), P(4, smin=2_000_000, smax=2_000_000, predicted=True), P(5)]
    s = compute_stats(ps, [], "INR", now=NOW).salary
    assert s.disclosed_count == 3 and s.predicted_count == 1 and s.missing_count == 1
    assert s.median == 700_000 and s.p25 == 650_000 and s.p75 == 900_000
    assert s.periods_detected == {"annual": 2, "monthly": 1}
    assert s.predicted_median == 2_000_000 and s.disclosure_share == 0.6


def test_currency_conversion_is_flagged():
    s = compute_stats([P(1, smin=100_000, smax=100_000, cc="us")], [], "INR", now=NOW).salary
    assert s.median > 5_000_000 and "USD" in s.fx_note


def test_skills_counted_once_per_posting_with_aliases_merged():
    ps = [P(1), P(2), P(3)]
    sk = [PostingSkills(posting_id="1", skills=["Postgres", "PostgreSQL", "MS Excel"]),
          PostingSkills(posting_id="2", skills=["postgresql", "excel"]), PostingSkills(posting_id="3", skills=["communication"]),
          PostingSkills(posting_id="999", skills=["SQL"])]  # not in sample: ignored
    st = compute_stats(ps, sk, "INR", now=NOW).skills
    top = {i.name: i.count for i in st.top_skills}
    assert top == {"PostgreSQL": 2, "Excel": 2}
    assert st.postings_with_skills == 2


def test_canonicalisation_and_keyword_extraction():
    assert canonical("k8s") == "Kubernetes" and canonical("React.js") == "React" and canonical("team player") is None
    assert canonicalise_list(["JS", "javascript", "Node JS"]) == ["JavaScript", "Node.js"]
    assert set(keyword_skills("Need SQL, Power BI and Postgres; R a plus")) >= {"SQL", "Power BI", "PostgreSQL", "R"}


@pytest.mark.parametrize("count,mixed,expected", [(30, False, "High"), (30, True, "Medium"), (29, False, "Medium"),
                                                  (10, True, "Low"), (9, False, "Low")])
def test_confidence_rule(count, mixed, expected):
    assert confidence_for(count, mixed)[0] == expected


def test_facts_carry_counts_and_evidence_from_data():
    ps = [P(i, company=f"C{i % 4}", smin=500_000 + i * 1000, smax=600_000 + i * 1000) for i in range(40)]
    stats = compute_stats(ps, [PostingSkills(posting_id=str(i), skills=["SQL"]) for i in range(40)], "INR", now=NOW)
    facts = {f.fact_id: f for f in build_facts(stats, "Data Analyst", "Bangalore", 30, 0)}
    assert facts["demand_volume"].posting_count == 40 and len(facts["demand_volume"].evidence_ids) == 40
    assert facts["pay_range"].confidence == "High"
    assert facts["lead_skill"].posting_count == 40
    band, _ = salary_band(stats)
    assert band.basis == "disclosed" and band.min == stats.salary.p25


def test_no_salary_data_gives_no_band():
    stats = compute_stats([P(i) for i in range(12)], [], "INR", now=NOW)
    band, note = salary_band(stats)
    assert band is None and "Insufficient pay data" in note


def test_outlook_rule_thin_market_and_zero():
    assert hiring_outlook(None, 0, 2).rating == "Hard to fill"
    stats = compute_stats([P(i, company=f"C{i}") for i in range(5)], [], "INR", now=NOW)
    o = hiring_outlook(stats, 5, 2)
    assert o.rating == "Hard to fill" and "thin-market" in o.signals["rule"]
    big = compute_stats([P(i, company=f"C{i % 60}", days=40) for i in range(150)], [], "INR", now=NOW)
    assert hiring_outlook(big, 150, 0).rating in {"Favourable", "Competitive"}


def test_every_insight_explains_what_it_means(graph, make_ctx):
    """Each insight carries a plain-English 'what this means' line, written by rules (no LLM)."""
    from scout import runner

    res = runner.start(graph, "Data Analyst, Bangalore", make_ctx())
    assert res.brief and res.brief.insights
    assert all(i.meaning for i in res.brief.insights)
    assert "What this means" in res.markdown
