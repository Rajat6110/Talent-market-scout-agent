"""Graph structure and the human-in-the-loop pause (interrupt + Command(resume) + MemorySaver)."""
from scout import runner


def test_graph_has_expected_nodes_and_routers(graph):
    nodes = set(graph.get_graph().nodes)
    for n in ["intake", "check_clarity", "clarify", "plan_search", "approve_plan", "fetch_postings",
              "assess_coverage", "broaden_search", "extract_skills", "analyse", "write_brief"]:
        assert n in nodes


def test_clear_request_skips_the_pause(graph, make_ctx):
    r = runner.start(graph, "Data Analyst, Bangalore", make_ctx())
    assert not r.paused
    assert r.brief.run_notes.questions_and_answers == []
    assert r.brief.run_notes.postings_analysed >= 30


def test_ambiguous_request_pauses_with_questions_and_resumes_same_thread(graph, make_ctx):
    ctx = make_ctx()
    r = runner.start(graph, "Engineer, Texas", ctx)
    assert r.paused and r.interrupt["type"] == "clarification"
    qs = r.interrupt["questions"]
    assert 1 <= len(qs) <= 3 and {q["field"] for q in qs} >= {"role", "location"}
    assert all(q["why"] for q in qs)
    # checkpoint is parked on the clarify node
    snap = graph.get_state({"configurable": {"thread_id": r.thread_id}})
    assert snap.next == ("clarify",)
    r2 = runner.resume(graph, r.thread_id, {"role": "Software", "location": "Austin"}, ctx)
    assert not r2.paused
    assert r2.brief.request.role == "Software Engineer" and r2.brief.request.location == "Austin"
    qa = r2.brief.run_notes.questions_and_answers
    assert [x.answer for x in qa] == ["Software", "Austin"]


def test_vague_answer_triggers_one_follow_up_then_proceeds_with_defaults(graph, make_ctx):
    ctx = make_ctx()
    r = runner.start(graph, "Engineer, Texas", ctx)
    r = runner.resume(graph, r.thread_id, {"role": "not sure", "location": "whatever"}, ctx)
    assert r.paused and r.interrupt["round"] == 2  # one follow-up
    r = runner.resume(graph, r.thread_id, ["idk", ""], ctx)
    assert not r.paused  # capped at 2 rounds
    notes = r.brief.run_notes
    assert any("Assumed" in a for a in notes.assumptions)
    assert any("still ambiguous" in w for w in notes.warnings)
    assert r.brief.request.role == "Software Engineer"


def test_answers_accept_list_or_string(graph, make_ctx):
    ctx = make_ctx()
    r = runner.start(graph, "Analyst, Bangalore", ctx)
    assert r.paused and len(r.interrupt["questions"]) == 1
    r = runner.resume(graph, r.thread_id, "data", ctx)
    assert not r.paused and r.brief.request.role == "Data Analyst"


def test_plan_approval_pause_and_edit(graph, make_ctx):
    ctx = make_ctx(require_plan_approval=True)
    r = runner.start(graph, "Data Analyst, Bangalore", ctx)
    assert r.paused and r.interrupt["type"] == "plan_approval"
    r = runner.resume(graph, r.thread_id, {"approved": True, "edits": {"max_days_old": 14, "title_variants": ["Data Analyst"]}}, ctx)
    assert not r.paused
    assert r.state["search_plan"].max_days_old == 14
    assert "edited" in r.brief.run_notes.plan_review
    assert all(a.max_days_old == 14 for a in r.brief.run_notes.search_attempts if a.round == 0)


def test_invalid_plan_edit_keeps_original(graph, make_ctx):
    ctx = make_ctx(require_plan_approval=True)
    r = runner.start(graph, "Data Analyst, Bangalore", ctx)
    r = runner.resume(graph, r.thread_id, {"edits": {"max_days_old": -5}}, ctx)
    assert not r.paused and "invalid" in r.brief.run_notes.plan_review


def test_store_remembers_explicit_currency_across_runs(graph, make_ctx):
    ctx = make_ctx(user_id="u1")
    r1 = runner.start(graph, "Data Analyst in Bangalore, pay in USD", ctx)
    assert r1.brief.request.currency == "USD"
    r2 = runner.start(graph, "Data Analyst, Mumbai", make_ctx(user_id="u1"))
    assert r2.brief.request.currency == "USD"
    assert any("saved currency" in a for a in r2.brief.run_notes.assumptions)
    r3 = runner.start(graph, "Data Analyst, Mumbai", make_ctx(user_id="someone-else"))
    assert r3.brief.request.currency in (None, "INR")


def test_form_details_are_structured_and_missing_location_is_asked(graph, make_ctx):
    """Regression: optional details used to be glued onto the text and garble role/location."""
    ctx = make_ctx()
    r = runner.start(graph, "Data analyst", ctx, overrides={"seniority": "junior", "work_mode": "hybrid", "currency": "INR"})
    assert r.paused and any(q["field"] == "location" for q in r.interrupt["questions"])
    req = r.state["request"]
    assert req.role.lower() == "data analyst" and req.location == ""
    assert (req.seniority, req.work_mode, req.currency) == ("junior", "hybrid", "INR")
    r = runner.resume(graph, r.thread_id, ["Bangalore"], ctx)
    assert not r.paused and r.brief.run_notes.postings_analysed > 0
    assert r.brief.request.location == "Bangalore" and r.brief.recommendations.job_title.lower().startswith(("data analyst", "junior data analyst"))


def test_parenthetical_notes_do_not_leak_into_fields():
    from scout.heuristics import parse_request
    r = parse_request("Data analyst (junior level, hybrid, pay in INR)")
    assert r.role.lower() == "data analyst" and r.location == "" and r.currency == "INR" and r.work_mode == "hybrid"
