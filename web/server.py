"""FastAPI backend for the web UI.

    uvicorn web.server:app --reload          # then open http://localhost:8000

Endpoints
    GET  /api/config                     providers, which keys are present, whether live mode is possible
    POST /api/runs                       start a run in the background -> {thread_id, status: "running"}
    GET  /api/runs/{thread_id}           poll: progress steps, then the brief or a pause (questions / plan)
    POST /api/runs/{thread_id}/resume    answer a pause; the run continues in the background

Keys: the server's own ``.env`` keys are used by default. The page can also send keys with a run
(``StartRun.keys``) so a visitor can use their own Adzuna and LLM keys. Those keys live only in this
process's memory for that run: they are not written to disk, logged, checkpointed or returned.

Each run is a LangGraph thread. A pause is ``interrupt()`` saved by the MemorySaver under
that ``thread_id``; ``resume`` continues it with ``Command(resume=...)``.
"""

from __future__ import annotations

import sys
import threading
import uuid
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
_JOBS: dict[str, dict] = {}           # thread_id -> {status, steps, result, error}
_CTX: dict[str, config.ScoutContext] = {}   # thread_id -> live run context (models, clients, visitor keys); memory only
_SECRETS: dict[str, list[str]] = {}   # thread_id -> visitor keys, only to scrub them from output
_LOCK = threading.Lock()


class RunKeys(BaseModel):
    """Keys a visitor types into the page. Used for one run, kept in memory only."""
    adzuna_app_id: Optional[str] = Field(default=None, max_length=200)
    adzuna_app_key: Optional[str] = Field(default=None, max_length=200)
    llm_api_key: Optional[str] = Field(default=None, max_length=500)

    def clean(self) -> "RunKeys":
        return RunKeys(**{k: (v.strip() or None) if isinstance(v, str) else None for k, v in self.model_dump().items()})


class StartRun(BaseModel):
    request: str = Field(min_length=1, max_length=300)
    mode: Literal["live", "demo"] = "demo"
    provider: Optional[Literal["anthropic", "openai", "gemini"]] = None
    approve_plan: bool = False
    user_id: str = Field(default="web-user", max_length=80)
    seniority: Optional[Literal["junior", "mid", "senior", "lead"]] = None
    work_mode: Optional[Literal["onsite", "hybrid", "remote"]] = None
    currency: Optional[str] = Field(default=None, max_length=3)
    keys: Optional[RunKeys] = None


class Resume(BaseModel):
    answer: Any


def _live_problems(provider: Optional[str], keys: Optional[RunKeys] = None) -> list[str]:
    keys = keys or RunKeys()
    problems = []
    if not ((keys.adzuna_app_id and keys.adzuna_app_key) or all(config.adzuna_credentials())):
        problems.append("ADZUNA_APP_ID / ADZUNA_APP_KEY")
    if not keys.llm_api_key and (key := missing_llm_key(provider)):
        problems.append(key)
    return problems


def _context(settings: dict, keys: Optional[RunKeys] = None) -> config.ScoutContext:
    keys = keys or RunKeys()
    if settings["mode"] == "live":
        provider = config.llm_settings(settings["provider"]).provider
        if keys.llm_api_key:
            llm = LLMProvider.from_key(provider, keys.llm_api_key)   # this run only, never cached
        else:
            llm = LLMProvider.from_env(provider)      # fresh per run: its circuit breaker is per run
        if keys.adzuna_app_id and keys.adzuna_app_key:
            jobs = AdzunaClient(keys.adzuna_app_id, keys.adzuna_app_key)
        else:
            jobs = AdzunaClient(*config.adzuna_credentials())
    else:
        llm, jobs = ScriptedLLM(), FixtureJobsClient()
    return config.ScoutContext(user_id=settings["user_id"], require_plan_approval=settings["approve_plan"], llm=llm, jobs=jobs)


def _scrub(value: Any, secrets: list[str]) -> Any:
    """Replace any visitor-supplied key that shows up in an error or a brief with ***."""
    if not secrets:
        return value
    if isinstance(value, str):
        for s in secrets:
            value = value.replace(s, "***")
        return value
    if isinstance(value, list):
        return [_scrub(v, secrets) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v, secrets) for k, v in value.items()}
    return value


def _payload(res: runner.StepResult) -> dict:
    return {
        "thread_id": res.thread_id,
        "status": "needs_input" if res.paused else "done",
        "interrupt": res.interrupt,
        "brief": res.brief.model_dump(mode="json") if res.brief else None,
        "markdown": res.markdown,
    }


def _launch(thread_id: str, work) -> dict:
    """Run ``work(on_step)`` in a background thread; progress lines land in ``_JOBS``."""
    job = {"status": "running", "steps": [], "result": None, "error": None}
    _JOBS[thread_id] = job
    secrets = [s for s in _SECRETS.get(thread_id, []) if s and len(s) >= 4]

    def target():
        try:
            res = work(lambda line: job["steps"].append(_scrub(line, secrets)))
            job["result"] = _scrub(_payload(res), secrets)
            job["status"] = job["result"]["status"]
        except Exception as e:  # noqa: BLE001 - surface any failure to the page instead of hanging
            job["status"], job["error"] = "error", _scrub(f"{type(e).__name__}: {e}", secrets)
        if job["status"] != "needs_input":       # run over: forget the visitor's keys
            _CTX.pop(thread_id, None)
            _SECRETS.pop(thread_id, None)

    threading.Thread(target=target, daemon=True).start()
    return {"thread_id": thread_id, "status": "running", "steps": []}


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
        "accepts_keys": True,
        "live_available": not _live_problems(default),
    }


# ---------------------------------------------------------------- long-term memory (LangGraph Store)
_PREFS_NS = "user_prefs"     # same namespace the intake / write_brief nodes use


@app.get("/api/prefs/{user_id}")
def get_prefs(user_id: str) -> dict:
    """What the Store remembers for this user across runs (currency, default country)."""
    item = GRAPH.store.get((_PREFS_NS, user_id[:80]), "defaults")
    return {"user_id": user_id, "prefs": dict(item.value) if item else {}}


@app.delete("/api/prefs/{user_id}")
def forget_prefs(user_id: str) -> dict:
    GRAPH.store.delete((_PREFS_NS, user_id[:80]), "defaults")
    return {"user_id": user_id, "prefs": {}}


@app.post("/api/runs")
def start_run(body: StartRun) -> dict:
    keys = (body.keys or RunKeys()).clean()
    if body.mode == "live" and (problems := _live_problems(body.provider, keys)):
        raise HTTPException(400, f"Live mode needs {', '.join(problems)}. Add them under 'Use your own keys', "
                                 "or on the server, or use demo data.")
    settings = body.model_dump(exclude={"keys"})      # keys are never stored with the run settings
    thread_id = f"run-{uuid.uuid4().hex[:10]}"
    _RUNS[thread_id] = settings
    overrides = {"seniority": body.seniority, "work_mode": body.work_mode, "currency": body.currency}
    try:
        ctx = _context(settings, keys)
    except Exception as e:  # noqa: BLE001 - e.g. a provider package rejects the key format
        raise HTTPException(400, _scrub(f"Could not set up the model: {type(e).__name__}: {e}",
                                        [v for v in keys.model_dump().values() if v]))
    if body.mode == "live":
        _CTX[thread_id] = ctx                # resume reuses the same models (and their circuit breaker)
        if any(keys.model_dump().values()):
            _SECRETS[thread_id] = [v for v in keys.model_dump().values() if v]
    return _launch(thread_id, lambda on_step: runner.start(GRAPH, body.request.strip(), ctx, thread_id=thread_id,
                                                            overrides=overrides, on_step=on_step))


@app.get("/api/runs/{thread_id}")
def get_run(thread_id: str) -> dict:
    job = _JOBS.get(thread_id)
    if job is None:
        raise HTTPException(404, "Unknown run. Start a new one.")
    out = {"thread_id": thread_id, "status": job["status"], "steps": list(job["steps"])}
    if job["status"] == "error":
        out["error"] = job["error"]
    elif job["result"]:
        out.update({k: v for k, v in job["result"].items() if k != "status"})
    return out


@app.post("/api/runs/{thread_id}/resume")
def resume_run(thread_id: str, body: Resume) -> dict:
    settings = _RUNS.get(thread_id)
    if settings is None:
        raise HTTPException(404, "This run is no longer available (the server may have restarted). Start a new one.")
    if _JOBS.get(thread_id, {}).get("status") == "running":
        raise HTTPException(409, "This run is still working.")
    snap = GRAPH.get_state({"configurable": {"thread_id": thread_id}})
    if not snap.next:
        raise HTTPException(409, "This run has already finished.")
    ctx = _CTX.get(thread_id) or _context(settings)
    return _launch(thread_id, lambda on_step: runner.resume(GRAPH, thread_id, body.answer, ctx, on_step=on_step))
