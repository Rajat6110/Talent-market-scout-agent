"""FastAPI backend for the web UI.

    uvicorn web.server:app --reload          # then open http://localhost:8000

Endpoints
    GET  /api/config                     providers, which keys are present, whether live mode is possible
    POST /api/runs                       start a run -> brief, or a pause (questions / plan to approve)
    POST /api/runs/{thread_id}/resume    answer a pause -> brief, or the next pause

Each run is a LangGraph thread. A pause is ``interrupt()`` saved by the MemorySaver under
that ``thread_id``; ``resume`` continues it with ``Command(resume=...)``.
"""

from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from scout import config, runner  # noqa: E402
from scout.graph import build_graph  # noqa: E402
from scout.llm import LLMProvider, ScriptedLLM, missing_llm_key  # noqa: E402
from scout.tools import AdzunaClient, FixtureJobsClient  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
app = FastAPI(title="Talent Market Scout", version="1.0")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

GRAPH = build_graph()                 # one checkpointer + store for the process
_RUNS: dict[str, dict] = {}           # thread_id -> run settings (mode, provider, ...)
_LLMS: dict[str, Any] = {}
_LOCK = threading.Lock()


class StartRun(BaseModel):
    request: str = Field(min_length=1, max_length=300)
    mode: Literal["live", "demo"] = "demo"
    provider: Optional[Literal["anthropic", "openai", "gemini"]] = None
    approve_plan: bool = False
    user_id: str = Field(default="web-user", max_length=80)
    seniority: Optional[Literal["junior", "mid", "senior", "lead"]] = None
    work_mode: Optional[Literal["onsite", "hybrid", "remote"]] = None
    currency: Optional[str] = Field(default=None, max_length=3)


class Resume(BaseModel):
    answer: Any


def _live_problems(provider: Optional[str]) -> list[str]:
    problems = []
    if not all(config.adzuna_credentials()):
        problems.append("ADZUNA_APP_ID / ADZUNA_APP_KEY")
    if key := missing_llm_key(provider):
        problems.append(key)
    return problems


def _context(settings: dict) -> config.ScoutContext:
    if settings["mode"] == "live":
        provider = config.llm_settings(settings["provider"]).provider
        with _LOCK:
            if provider not in _LLMS:
                _LLMS[provider] = LLMProvider.from_env(provider)
        app_id, app_key = config.adzuna_credentials()
        llm, jobs = _LLMS[provider], AdzunaClient(app_id, app_key)
    else:
        llm, jobs = ScriptedLLM(), FixtureJobsClient()
    return config.ScoutContext(user_id=settings["user_id"], require_plan_approval=settings["approve_plan"], llm=llm, jobs=jobs)


def _payload(res: runner.StepResult) -> dict:
    return {
        "thread_id": res.thread_id,
        "status": "needs_input" if res.paused else "done",
        "interrupt": res.interrupt,
        "brief": res.brief.model_dump(mode="json") if res.brief else None,
        "markdown": res.markdown,
    }


@app.get("/")
def index() -> FileResponse:
    return FileResponse(STATIC / "index.html")


@app.get("/api/config")
def get_config() -> dict:
    keyed = config.providers_with_keys()
    default = config.llm_settings().provider
    return {
        "providers": [{"id": p, "label": spec["label"], "has_key": p in keyed, "model": config.llm_settings(p).model}
                      for p, spec in config.PROVIDERS.items()],
        "default_provider": default,
        "adzuna_ready": all(config.adzuna_credentials()),
        "live_available": not _live_problems(default),
    }


@app.post("/api/runs")
def start_run(body: StartRun) -> dict:
    if body.mode == "live" and (problems := _live_problems(body.provider)):
        raise HTTPException(400, f"Live mode needs {', '.join(problems)} on the server. Use demo mode or add the keys.")
    settings = body.model_dump()
    overrides = {"seniority": body.seniority, "work_mode": body.work_mode, "currency": body.currency}
    res = runner.start(GRAPH, body.request.strip(), _context(settings), overrides=overrides)
    _RUNS[res.thread_id] = settings
    return _payload(res)


@app.post("/api/runs/{thread_id}/resume")
def resume_run(thread_id: str, body: Resume) -> dict:
    settings = _RUNS.get(thread_id)
    if settings is None:
        raise HTTPException(404, "This run is no longer available (the server may have restarted). Start a new one.")
    snap = GRAPH.get_state({"configurable": {"thread_id": thread_id}})
    if not snap.next:
        raise HTTPException(409, "This run has already finished.")
    return _payload(runner.resume(GRAPH, thread_id, body.answer, _context(settings)))
