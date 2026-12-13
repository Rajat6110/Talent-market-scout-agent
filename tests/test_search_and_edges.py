"""Fetching, broadening, batching and the spec's edge cases."""
from scout import config, runner
from scout.llm import ScriptedLLM
from scout.schemas import BriefDraft, SkillBatch


def test_tool_calls_are_logged_and_deduped(graph, make_ctx):
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx())
    notes = r.brief.run_notes
    assert notes.search_attempts and all(a.results >= 0 for a in notes.search_attempts)
    assert notes.postings_fetched > notes.postings_after_dedupe  # duplicates across title variants removed
    ids = [p.id for p in r.state["postings"]]
    assert len(ids) == len(set(ids))
    assert r.state["messages"]  # tool-calling conversation recorded


def test_niche_query_broadens_twice_then_continues(graph, make_ctx):
    r = runner.start(graph, "Actuary, Kochi", make_ctx())
    notes = r.brief.run_notes
    assert notes.retries_used == config.MAX_BROADEN_RETRIES
    assert {a.round for a in notes.search_attempts} == {0, 1, 2}
    assert any("broadening (retry 2/2)" in w for w in notes.warnings)
    assert any("Widened the search area" in a for a in notes.assumptions)
    assert r.brief.run_notes.postings_analysed > 0


def test_zero_postings_returns_valid_honest_brief(graph, make_ctx):
    r = runner.start(graph, "Underwater Basket Weaver, London", make_ctx())
    b = r.brief
    assert b.run_notes.postings_analysed == 0 and b.run_notes.retries_used == 2
    assert b.hiring_outlook.rating == "Hard to fill" and "Insufficient data" in b.hiring_outlook.reason
    assert b.recommendations.salary_band is None
    assert b.insights[0].posting_count == 0 and b.insights[0].confidence == "Low"
    assert "No relevant postings" in r.markdown


def test_more_than_200_postings_fans_out_in_batches(graph, make_ctx):
    r = runner.start(graph, "Software Engineer, London", make_ctx())
    n = r.brief.run_notes.postings_analysed
    assert n > 200
    expected = -(-n // config.SKILL_BATCH_SIZE)
    assert r.brief.run_notes.batches == expected
    assert sorted(r.state["batches"]) == list(range(expected))
    assert any("Large sample" in w for w in r.brief.run_notes.warnings)
    # every analysed posting got skills from exactly one batch
    assert len({ps.posting_id for ps in r.state["skill_results"]}) == n


def test_api_failure_never_crashes(graph, make_ctx, failing_jobs):
    jobs = failing_jobs()
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx(jobs_client=jobs))
    b = r.brief
    assert b.run_notes.postings_analysed == 0
    assert any("Jobs API error" in w for w in b.run_notes.warnings)
    assert all(a.error for a in b.run_notes.search_attempts)


def test_auth_failure_stops_without_broadening(graph, make_ctx, failing_jobs):
    jobs = failing_jobs(error="Adzuna rejected the credentials", fatal=True)
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx(jobs_client=jobs))
    assert r.brief.run_notes.retries_used == 0 and jobs.calls == 1
    assert "credentials" in r.brief.hiring_outlook.reason


def test_hourly_pay_is_normalised_to_annual(graph, make_ctx):
    ctx = make_ctx()
    r = runner.start(graph, "Registered Nurse, Ohio", ctx)
    assert r.paused  # a whole state is ambiguous: ask whether to cover all of it
    r = runner.resume(graph, r.thread_id, {"location": "All of Ohio"}, ctx)
    sal = r.state["stats"].salary
    assert sal.periods_detected.get("hourly", 0) > 10
    assert 50_000 < sal.median < 130_000  # annual USD, not $40
    assert any("hourly" in a for a in r.brief.run_notes.assumptions)


def test_malformed_llm_output_falls_back_without_crash(graph, make_ctx):
    llm = ScriptedLLM(overrides={SkillBatch: ValueError("malformed JSON"), BriefDraft: ValueError("validation error")})
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx(llm=llm))
    assert r.brief.insights and r.brief.recommendations.top_skills
    assert any("rule-based fallback" in w for w in r.brief.run_notes.warnings)


def test_brief_rejects_invented_numbers_and_repairs(graph, make_ctx):
    def liar(payload):
        fid = payload["facts"][0]["fact_id"]
        return BriefDraft(summary="The market has 12345 openings.", insights=[{"fact_id": fid, "text": "There are 99999 jobs."}],
                          recommended_job_title="Data Analyst", outlook_reason="Because 4242.")
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx(llm=ScriptedLLM(overrides={BriefDraft: liar})))
    b = r.brief
    assert "12345" not in b.summary and "99999" not in b.insights[0].text and "4242" not in b.hiring_outlook.reason
    assert any("unsupported numbers" in w for w in b.run_notes.warnings)


def test_empty_request_does_not_crash(graph, make_ctx):
    ctx = make_ctx()
    r = runner.start(graph, "", ctx)
    assert r.paused
    r = runner.resume(graph, r.thread_id, ["", ""], ctx)
    r = runner.resume(graph, r.thread_id, ["", ""], ctx) if r.paused else r
    assert r.brief is not None
