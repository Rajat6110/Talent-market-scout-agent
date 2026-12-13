"""Jobs API layer: normalisation, retries/backoff, structured errors, fixture client, tool."""
import httpx

from scout.tools import AdzunaClient, FixtureJobsClient, make_search_jobs_tool, normalise_posting


def _client(handler, attempts=3):
    return AdzunaClient("id", "key", transport=httpx.MockTransport(handler), max_attempts=attempts, backoff_multiplier=0)


def test_normalise_strips_html_and_flags_predicted(page_sample):
    rows = [normalise_posting(r, "in") for r in page_sample["results"]]
    assert rows[2] is None  # unusable row dropped, no crash
    p = rows[0]
    assert p.title == "Senior Data Analyst"
    assert "&amp;" not in p.description and "Python & Excel" in p.description
    assert p.salary_is_predicted is False and p.salary_min == 900000
    assert rows[1].salary_is_predicted is True


def test_retries_on_429_then_succeeds(page_sample):
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(429) if calls["n"] < 3 else httpx.Response(200, json=page_sample)

    res = _client(handler).search("data analyst", "Bangalore", "in", 30, 1)
    assert res.error is None and len(res.postings) == 2 and calls["n"] == 3


def test_persistent_5xx_becomes_structured_error():
    res = _client(lambda req: httpx.Response(503)).search("x", "", "in", 30, 1)
    assert res.postings == [] and "after 3 attempts" in res.error and not res.fatal


def test_timeout_becomes_structured_error():
    def handler(req):
        raise httpx.ReadTimeout("slow", request=req)

    res = _client(handler).search("x", "", "in", 30, 1)
    assert res.error and "after 3 attempts" in res.error


def test_auth_error_is_fatal_and_not_retried():
    calls = {"n": 0}

    def handler(req):
        calls["n"] += 1
        return httpx.Response(401)

    res = _client(handler).search("x", "", "in", 30, 1)
    assert res.fatal and calls["n"] == 1


def test_unsupported_country_is_structured():
    res = _client(lambda r: httpx.Response(200, json={})).search("x", "", "jp", 30, 1)
    assert res.fatal and "does not cover" in res.error


def test_fixture_client_filters_and_paginates():
    c = FixtureJobsClient()
    p1 = c.search("data analyst", "Bangalore", "in", 60, 1)
    p2 = c.search("data analyst", "Bangalore", "in", 60, 2)
    assert len(p1.postings) == 50 and p1.total_available > 50
    assert {p.id for p in p1.postings}.isdisjoint({p.id for p in p2.postings})
    assert all("bangalore" in (p.location + " ".join(p.area)).lower() for p in p1.postings)
    assert c.search("zzzunknownrole", "", "in", 30, 1).postings == []


def test_tool_returns_summary_and_artifact():
    tool = make_search_jobs_tool(FixtureJobsClient())
    msg = tool.invoke({"type": "tool_call", "id": "c1", "name": "search_jobs",
                       "args": {"what": "actuary", "where": "Kochi", "country": "in", "max_days_old": 90, "page": 1}})
    assert "postings on page 1" in msg.content
    assert msg.artifact.postings and all(p.title for p in msg.artifact.postings)
