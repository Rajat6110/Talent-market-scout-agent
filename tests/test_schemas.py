from scout.schemas import (HiringOutlook, HiringRequest, Insight, MarketBrief, Recommendation, RunNotes,
                           SalaryBand, SearchPlan)


def test_market_brief_round_trips_to_json():
    b = MarketBrief(
        request=HiringRequest(role="Data Analyst", location="Bangalore", country_code="in"),
        summary="Demand is steady.",
        insights=[Insight(text="t", dimension="pay", confidence="High", posting_count=40, evidence_ids=["1", "2"])],
        recommendations=Recommendation(job_title="Data Analyst", top_skills=["SQL"],
                                       salary_band=SalaryBand(min=1, max=2, currency="INR", basis="disclosed", sample_size=40)),
        hiring_outlook=HiringOutlook(rating="Competitive", reason="r", score=50),
        run_notes=RunNotes(),
    )
    again = MarketBrief.model_validate_json(b.model_dump_json())
    assert again == b


def test_search_plan_dedupes_variants():
    p = SearchPlan(title_variants=["Data Analyst", "data analyst ", "BI Analyst"], location="", country_code="in")
    assert p.title_variants == ["Data Analyst", "BI Analyst"]
