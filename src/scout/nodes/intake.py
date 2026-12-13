"""intake: normalise the raw request into a HiringRequest and apply stored preferences."""

from __future__ import annotations

from langgraph.runtime import Runtime

from .. import heuristics
from ..config import ScoutContext
from ..schemas import HiringRequest
from ..state import ScoutState
from .common import ctx

PREFS_NS = "user_prefs"


def load_prefs(runtime: Runtime | None) -> dict:
    store = getattr(runtime, "store", None)
    if store is None:
        return {}
    item = store.get((PREFS_NS, ctx(runtime).user_id), "defaults")
    return dict(item.value) if item else {}


def intake(state: ScoutState, runtime: Runtime[ScoutContext]) -> dict:
    raw = state.get("raw_request")
    warnings, assumptions = [], []
    if isinstance(raw, HiringRequest):
        req = raw
    elif isinstance(raw, dict):
        try:
            req = HiringRequest.model_validate({"location": "", **raw})
        except Exception:  # noqa: BLE001
            req = heuristics.parse_request(f"{raw.get('role', '')}, {raw.get('location', '')}")
            warnings.append("Request fields were malformed; parsed them as text.")
    else:
        text = str(raw or "").strip()
        if not text:
            req = HiringRequest(role="", location="")
            warnings.append("Empty hiring request received.")
        else:
            # a cheap rule-based parse is enough here: check_clarity (LLM) reviews and refines it next,
            # which saves one model call per run (matters on free-tier rate limits)
            req = heuristics.parse_request(text)
            if not req.details and text != f"{req.role}, {req.location}":
                req.details = f"Original request: {text}"
    for field, value in (state.get("request_overrides") or {}).items():
        if field in ("seniority", "work_mode", "currency") and value:
            setattr(req, field, value.upper() if field == "currency" else value.lower())
    if req.country_code is None:
        req.country_code = heuristics.country_for(req.location)

    currency_explicit = bool(req.currency)
    prefs = load_prefs(runtime)
    if prefs.get("currency") and not req.currency:
        req.currency = prefs["currency"]
        assumptions.append(f"Reported pay in {req.currency} (your saved currency preference).")
    if prefs.get("country_code") and not req.country_code and not req.location.strip():
        req.country_code = prefs["country_code"]
        assumptions.append(f"Searched country '{req.country_code}' (your saved default country).")
    return {"request": req, "currency_explicit": currency_explicit, "clarify_rounds": 0, "retry_count": 0, "warnings": warnings, "assumptions": assumptions}
