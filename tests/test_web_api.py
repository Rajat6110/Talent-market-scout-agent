"""FastAPI backend: start -> pause -> resume on the same thread -> brief."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    for k in ["ADZUNA_APP_ID", "ADZUNA_APP_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"]:
        monkeypatch.delenv(k, raising=False)
    from web.server import app
    return TestClient(app)


def wait(client, r, timeout=30):
    """Poll a background run until it pauses, finishes or fails."""
    import time
    tid = r.json()["thread_id"] if hasattr(r, "json") else r["thread_id"]
    end = time.time() + timeout
    while time.time() < end:
        out = client.get(f"/api/runs/{tid}").json()
        if out["status"] != "running":
            return out
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def test_index_and_config(client):
    assert "Talent Market Scout" in client.get("/").text
    cfg = client.get("/api/config").json()
    assert {p["id"] for p in cfg["providers"]} == {"anthropic", "openai", "gemini"}
    assert cfg["live_available"] is False


def test_clarify_pause_and_resume(client):
    r = wait(client, client.post("/api/runs", json={"request": "Engineer, Texas", "mode": "demo"}))
    assert r["status"] == "needs_input" and r["interrupt"]["type"] == "clarification"
    assert any("clear" in s for s in r["steps"])  # live progress lines
    r2 = wait(client, client.post(f"/api/runs/{r['thread_id']}/resume", json={"answer": ["Software", "All of Texas"]}))
    assert r2["status"] == "done" and r2["thread_id"] == r["thread_id"]
    assert any("Fetched postings" in s for s in r2["steps"]) and any("Wrote the brief" in s for s in r2["steps"])
    assert r2["brief"]["request"]["role"] == "Software Engineer" and r2["markdown"].startswith("# Talent market brief")
    again = client.post(f"/api/runs/{r['thread_id']}/resume", json={"answer": "x"})
    assert again.status_code == 409


def test_plan_approval_with_edits(client):
    r = wait(client, client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "demo", "approve_plan": True}))
    assert r["interrupt"]["type"] == "plan_approval"
    r2 = wait(client, client.post(f"/api/runs/{r['thread_id']}/resume", json={"answer": {"approved": True, "edits": {"max_days_old": 14}}}))
    assert r2["status"] == "done" and "edited" in r2["brief"]["run_notes"]["plan_review"]


def test_live_without_keys_is_a_clear_400(client):
    r = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live", "provider": "gemini"})
    assert r.status_code == 400 and "GOOGLE_API_KEY" in r.json()["detail"]


def test_unknown_thread_404(client):
    assert client.post("/api/runs/nope/resume", json={"answer": "x"}).status_code == 404
    assert client.get("/api/runs/nope").status_code == 404
