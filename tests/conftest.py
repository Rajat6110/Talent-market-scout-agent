import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def page_sample() -> dict:
    return json.loads((FIXTURES / "adzuna_page_sample.json").read_text())


from scout.config import ScoutContext  # noqa: E402
from scout.graph import build_graph  # noqa: E402
from scout.llm import ScriptedLLM  # noqa: E402
from scout.tools import FixtureJobsClient, JobsResult  # noqa: E402


@pytest.fixture
def graph():
    return build_graph()


@pytest.fixture
def jobs():
    return FixtureJobsClient()


@pytest.fixture
def make_ctx(jobs):
    def _make(llm=None, jobs_client=None, **kw):
        return ScoutContext(llm=llm or ScriptedLLM(), jobs=jobs_client or jobs, **kw)
    return _make


class FailingJobs:
    """Jobs client that always fails like an exhausted-retries Adzuna call."""
    source_name = "failing"

    def __init__(self, error="Jobs API failed after 3 attempts (HTTP 503)", fatal=False):
        self.error, self.fatal, self.calls = error, fatal, 0

    def search(self, **kw):
        self.calls += 1
        return JobsResult(error=self.error, fatal=self.fatal)


@pytest.fixture
def failing_jobs():
    return FailingJobs
