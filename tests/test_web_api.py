"""FastAPI backend: start -> pause -> resume on the same thread -> brief."""
import json
import re
from pathlib import Path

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


# ---------------------------------------------------------------- visitor-supplied keys
def test_live_with_typed_keys_uses_them_and_never_returns_them(client, monkeypatch):
    """Keys typed on the page build this run's clients, and never appear in any response."""
    import web.server as server
    from scout.llm import ScriptedLLM
    from scout.tools import FixtureJobsClient

    seen = {}

    def fake_from_key(provider, api_key):
        seen["llm"] = (provider, api_key)
        return ScriptedLLM()

    class FakeAdzuna(FixtureJobsClient):
        def __init__(self, app_id, app_key):
            super().__init__()
            seen["adzuna"] = (app_id, app_key)

    monkeypatch.setattr(server.LLMProvider, "from_key", staticmethod(fake_from_key))
    monkeypatch.setattr(server, "AdzunaClient", FakeAdzuna)
    keys = {"adzuna_app_id": "id-SECRET-1", "adzuna_app_key": "key-SECRET-2", "llm_api_key": "llm-SECRET-3"}
    r = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live", "provider": "gemini", "keys": keys})
    assert r.status_code == 200, r.text
    done = wait(client, r)
    assert done["status"] == "done"
    assert seen == {"llm": ("gemini", "llm-SECRET-3"), "adzuna": ("id-SECRET-1", "key-SECRET-2")}
    assert "SECRET" not in json.dumps(done) + json.dumps(r.json())
    assert "keys" not in server._RUNS[done["thread_id"]]          # not kept with the run settings
    assert done["thread_id"] not in server._CTX                    # forgotten once the run ends


def test_live_with_only_some_keys_is_a_clear_400(client):
    r = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "live", "provider": "gemini",
                                       "keys": {"llm_api_key": "x" * 20}})
    assert r.status_code == 400
    assert "ADZUNA" in r.json()["detail"] and "GOOGLE_API_KEY" not in r.json()["detail"]


def test_adzuna_errors_never_contain_the_key():
    import httpx
    from scout.tools import AdzunaClient

    def boom(request):
        raise httpx.ConnectError(f"failed for {request.url}")

    c = AdzunaClient("my-app-id", "my-app-key", transport=httpx.MockTransport(boom), max_attempts=1, backoff_multiplier=0)
    res = c.search("data analyst", "Bangalore", "in", 30, 1)
    assert res.error and "my-app-key" not in res.error and "my-app-id" not in res.error


def test_memory_endpoint_shows_and_forgets_remembered_currency(client):
    """Long-term memory (LangGraph Store): an explicit currency is remembered across runs and can be forgotten."""
    uid = "mem-test-user"
    r = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "demo", "user_id": uid, "currency": "USD"})
    assert wait(client, r)["status"] == "done"
    prefs = client.get(f"/api/prefs/{uid}").json()["prefs"]
    assert prefs.get("currency") == "USD"
    r2 = client.post("/api/runs", json={"request": "Data Analyst, Bangalore", "mode": "demo", "user_id": uid})
    done = wait(client, r2)
    assert done["brief"]["hiring_outlook"] and "USD" in done["markdown"]     # remembered on the next run
    assert client.delete(f"/api/prefs/{uid}").json()["prefs"] == {}
    assert client.get(f"/api/prefs/{uid}").json()["prefs"] == {}


# ---------------------------------------------------------------- the page itself
STATIC = Path(__file__).resolve().parents[1] / "web" / "static"


def test_every_asset_the_page_uses_exists():
    files = "".join((STATIC / n).read_text(encoding="utf-8") for n in ("index.html", "app.css", "intro.js", "scene.js"))
    paths = set(re.findall(r"/static/([\w./-]+)", files))
    assert {"media/intro.mp4", "media/intro-720.mp4", "media/poster.jpg", "city.js"} <= paths
    assert [p for p in sorted(paths) if not (STATIC / p).is_file()] == []


def test_every_element_the_scripts_look_up_exists():
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    js = "".join((STATIC / n).read_text(encoding="utf-8") for n in ("app.js", "intro.js", "scene.js"))
    wanted = set(re.findall(r"""\$\(["']#([\w-]+)["']\)""", js)) | set(re.findall(r"""getElementById\("([\w-]+)"\)""", js))
    known = set(re.findall(r'id="([\w-]+)"', html + js))
    if 'id="a${i}"' in js:                       # answer boxes are numbered: a0, a1, ...
        known.add("a0")
    assert wanted - known == set()


def test_intro_film_can_be_seeked(client):
    """Safari only plays video from servers that answer range requests."""
    r = client.get("/static/media/intro.mp4", headers={"Range": "bytes=0-99"})
    assert r.status_code == 206 and len(r.content) == 100 and r.headers["content-type"] == "video/mp4"
