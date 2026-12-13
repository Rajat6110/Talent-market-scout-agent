import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def page_sample() -> dict:
    return json.loads((FIXTURES / "adzuna_page_sample.json").read_text())
