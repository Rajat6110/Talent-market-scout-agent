"""The jobs-data layer and the ``search_jobs`` LangChain tool.

* ``AdzunaClient``   live Adzuna REST client (httpx, 10 s timeout, tenacity backoff).
* ``FixtureJobsClient`` serves saved Adzuna-shaped JSON so tests and the offline demo
  run without keys. It filters and paginates like the real API.
* ``make_search_jobs_tool`` wraps either client as a ``@tool`` the model calls via
  ``bind_tools``. The tool returns a short summary to the model and the full postings
  as an artifact, so posting text never bloats the conversation.

API failures never raise out of the tool: they come back as ``JobsResult.error`` and
are logged into state, where the graph can route on them.
"""

from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Protocol

import logging

import httpx
from langchain_core.tools import tool
from tenacity import (
    RetryError,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from . import config
from .schemas import ADZUNA_COUNTRIES, Posting

log = logging.getLogger(__name__)
ADZUNA_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
_TAG_RE = re.compile(r"<[^>]+>")


@dataclass
class JobsResult:
    postings: list[Posting] = field(default_factory=list)
    total_available: Optional[int] = None
    error: Optional[str] = None
    fatal: bool = False  # True for auth/config errors where retrying or broadening is pointless


class JobsClient(Protocol):
    source_name: str

    def search(self, what: str, where: str, country: str, max_days_old: int, page: int) -> JobsResult: ...


# ------------------------------------------------------------------ normalisation
def clean_text(text: str | None) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", text))).strip()


def _to_float(v) -> Optional[float]:
    try:
        f = float(v)
        return f if f > 0 else None
    except (TypeError, ValueError):
        return None


def _parse_dt(v) -> Optional[datetime]:
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def normalise_posting(raw: dict, country: str, source_query: str = "") -> Optional[Posting]:
    """Turn one raw Adzuna result into a ``Posting``. Returns None for unusable rows."""
    pid = raw.get("id")
    title = clean_text(raw.get("title"))
    if not pid or not title:
        return None
    loc = raw.get("location") or {}
    company = (raw.get("company") or {}).get("display_name") or "Unknown"
    category = (raw.get("category") or {}).get("label")
    return Posting(
        id=str(pid),
        title=title,
        company=clean_text(company) or "Unknown",
        location=clean_text(loc.get("display_name")),
        area=[str(a) for a in (loc.get("area") or [])],
        created=_parse_dt(raw.get("created")),
        salary_min=_to_float(raw.get("salary_min")),
        salary_max=_to_float(raw.get("salary_max")),
        salary_is_predicted=str(raw.get("salary_is_predicted", "0")) == "1",
        contract_time=raw.get("contract_time"),
        contract_type=raw.get("contract_type"),
        category=category,
        description=clean_text(raw.get("description")),
        redirect_url=raw.get("redirect_url") or "",
        country_code=country,
        source_query=source_query,
    )


# ------------------------------------------------------------------ live client
class _Retryable(Exception):
    pass


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, (_Retryable, httpx.TimeoutException, httpx.TransportError))


class AdzunaClient:
    source_name = "adzuna-live"

    def __init__(self, app_id: str, app_key: str, timeout: float = config.ADZUNA_TIMEOUT_S,
                 transport: httpx.BaseTransport | None = None, max_attempts: int = config.ADZUNA_MAX_ATTEMPTS,
                 backoff_multiplier: float = 1.0):
        self.app_id, self.app_key = app_id, app_key
        # A named client and an explicit Accept header: some API gateways reject the bare default
        # "python-httpx" agent from cloud IPs with a 403 that looks like a credentials error.
        self._client = httpx.Client(timeout=timeout, transport=transport,
                                    headers={"User-Agent": "TalentMarketScout/1.0 (+https://github.com/Rajat6110/Talent-market-scout-agent)",
                                             "Accept": "application/json"})
        self._max_attempts = max_attempts
        self._backoff = backoff_multiplier

    def _scrub(self, text: str) -> str:
        """Remove the credentials from an error message (httpx errors include the full URL)."""
        for secret in (self.app_key, self.app_id):
            if secret:
                text = text.replace(secret, "***")
        return text

    def _get(self, url: str, params: dict) -> dict:
        @retry(
            retry=retry_if_exception(_is_retryable),
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(multiplier=self._backoff, min=0, max=4),
            reraise=False,
        )
        def _call() -> dict:
            resp = self._client.get(url, params=params)
            if resp.status_code == 429 or resp.status_code >= 500:
                raise _Retryable(f"HTTP {resp.status_code}")
            resp.raise_for_status()
            return resp.json()

        return _call()

    def search(self, what: str, where: str, country: str, max_days_old: int, page: int) -> JobsResult:
        country = country.lower()
        if country not in ADZUNA_COUNTRIES:
            return JobsResult(error=f"Adzuna does not cover country '{country}'", fatal=True)
        params = {
            "app_id": self.app_id, "app_key": self.app_key,
            "results_per_page": config.ADZUNA_RESULTS_PER_PAGE,
            "what": what, "max_days_old": max_days_old,
            "content-type": "application/json",
        }
        if where:
            params["where"] = where
        url = ADZUNA_URL.format(country=country, page=max(1, page))
        try:
            data = self._get(url, params)
        except RetryError as e:  # retries exhausted
            last = e.last_attempt.exception() if e.last_attempt else None
            return JobsResult(error=self._scrub(f"Jobs API failed after {self._max_attempts} attempts ({last})"))
        except httpx.HTTPStatusError as e:
            code = e.response.status_code
            fatal = code in (401, 403)
            detail = self._scrub(" ".join(e.response.text.split())[:200])
            log.warning("Adzuna HTTP %s for %s: %s", code, country, detail)
            if code == 401 or (code == 403 and "AUTH" in detail.upper()):
                msg = (f"Adzuna rejected the credentials (HTTP {code}: {detail}). Check the app ID (short) "
                       "and app key (long) are not swapped")
            elif code == 403:
                msg = f"Adzuna refused the request (HTTP 403, not necessarily the keys): {detail}"
            else:
                msg = f"Adzuna HTTP {code}: {detail}"
            return JobsResult(error=msg, fatal=fatal)
        except (ValueError, httpx.HTTPError) as e:
            return JobsResult(error=self._scrub(f"Jobs API error: {e}"))
        q = f"{what} | {where or country}"
        postings = [p for r in data.get("results", []) if (p := normalise_posting(r, country, q))]
        return JobsResult(postings=postings, total_available=data.get("count"))


# ------------------------------------------------------------------ fixture client
def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9+#]+", text.lower()) if t]


class FixtureJobsClient:
    """Serves bundled Adzuna-shaped JSON pools (``src/scout/data/adzuna_<cc>.json``).

    Mimics Adzuna semantics closely enough for the graph to behave realistically:
    keyword match on title+description, ``where`` match on location/area, ``max_days_old``
    filter and 50-per-page pagination. Dates are rebased so fixtures never go stale.
    """

    source_name = "fixtures (synthetic Adzuna-shaped data)"

    def __init__(self, data_dir: Path | None = None, now: datetime | None = None):
        self.data_dir = Path(data_dir or config.DATA_DIR)
        self.now = now or datetime.now(timezone.utc)
        self._pools: dict[str, list[dict]] = {}
        self.calls: list[dict] = []

    def _pool(self, country: str) -> list[dict]:
        if country not in self._pools:
            path = self.data_dir / f"adzuna_{country}.json"
            if not path.exists():
                self._pools[country] = []
            else:
                blob = json.loads(path.read_text())
                generated = _parse_dt(blob.get("generated_at")) or self.now
                shift = self.now - generated
                rows = []
                for r in blob.get("results", []):
                    r = dict(r)
                    dt = _parse_dt(r.get("created"))
                    if dt:
                        r["created"] = (dt + shift).isoformat()
                    rows.append(r)
                self._pools[country] = rows
        return self._pools[country]

    def search(self, what: str, where: str, country: str, max_days_old: int, page: int) -> JobsResult:
        self.calls.append({"what": what, "where": where, "country": country, "max_days_old": max_days_old, "page": page})
        country = country.lower()
        if country not in ADZUNA_COUNTRIES:
            return JobsResult(error=f"Adzuna does not cover country '{country}'", fatal=True)
        what_t = _tokens(what)
        where_t = _tokens(where)
        cutoff = self.now - timedelta(days=max_days_old)
        hits = []
        for r in self._pool(country):
            text = set(_tokens(clean_text(r.get("title")) + " " + clean_text(r.get("description"))))
            if what_t and not all(t in text for t in what_t):
                continue
            if where_t:
                loc = r.get("location") or {}
                loc_t = set(_tokens(" ".join([loc.get("display_name", "")] + list(loc.get("area") or []))))
                if not all(t in loc_t for t in where_t):
                    continue
            dt = _parse_dt(r.get("created"))
            if dt and dt < cutoff:
                continue
            hits.append(r)
        per = config.ADZUNA_RESULTS_PER_PAGE
        start = (max(1, page) - 1) * per
        q = f"{what} | {where or country}"
        postings = [p for r in hits[start:start + per] if (p := normalise_posting(r, country, q))]
        return JobsResult(postings=postings, total_available=len(hits))


def default_jobs_client() -> JobsClient:
    app_id, app_key = config.adzuna_credentials()
    if config.offline_mode() or not (app_id and app_key):
        return FixtureJobsClient()
    return AdzunaClient(app_id, app_key)


# ------------------------------------------------------------------ the LangChain tool
def make_search_jobs_tool(client: JobsClient):
    """Build the ``search_jobs`` tool bound to a specific jobs client."""

    @tool(response_format="content_and_artifact")
    def search_jobs(what: str, where: str, country: str, max_days_old: int = 30, page: int = 1):
        """Search live job postings on Adzuna.

        Args:
            what: Job-title keywords, e.g. "data analyst". Use one title variant per call.
            where: City, region or state, e.g. "Bangalore" or "Texas". Use "" for the whole country.
            country: Two-letter Adzuna country code: in, us, gb, ca, au, de, fr, sg, ...
            max_days_old: Only return postings newer than this many days.
            page: Results page (50 postings per page). Request page 2+ only if page 1 was full
                and more postings are still needed.

        Returns a one-line summary (results on this page, total available, or an error);
        the postings themselves are stored for analysis.
        """
        res = client.search(what=what, where=where, country=country, max_days_old=max_days_old, page=page)
        if res.error:
            content = f"ERROR: {res.error}"
        else:
            more = (res.total_available or 0) > page * config.ADZUNA_RESULTS_PER_PAGE
            content = (f"{len(res.postings)} postings on page {page} for '{what}' in '{where or country}'"
                       f" (total available: {res.total_available}; more pages: {'yes' if more else 'no'})")
        return content, res

    return search_jobs
