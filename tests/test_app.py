"""Streamlit UI drives the pause and resume end to end (demo mode, AppTest, no browser)."""
import os
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parents[1] / "app.py")


@pytest.fixture(autouse=True)
def _no_keys(monkeypatch):
    for k in ["ADZUNA_APP_ID", "ADZUNA_APP_KEY", "ANTHROPIC_API_KEY"]:
        monkeypatch.delenv(k, raising=False)


def _submit(at, label):
    next(b for b in at.button if b.label == label).click()
    at.run(timeout=60)


def test_ui_clarify_pause_then_brief():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.text_input[0].input("Engineer, Texas")
    _submit(at, "Scout the market")
    assert any("A few questions" in s.value for s in at.subheader)
    _submit(at, "Continue with these answers")  # defaults: Software / All of Texas
    assert not at.exception
    assert any(t.label == "Postings analysed" for t in at.metric)
    assert any("Advertise as:** Software Engineer" in m.value for m in at.markdown)


def test_ui_plan_approval_pause():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.toggle[0].set_value(True)
    at.text_input[0].input("Data Analyst, Bangalore")
    _submit(at, "Scout the market")
    assert any("Review the search plan" in s.value for s in at.subheader)
    _submit(at, "Approve and fetch postings")
    assert not at.exception and any(t.label == "Postings analysed" for t in at.metric)
