"""Streamlit UI for the Talent Market Scout Agent.

    streamlit run app.py

Handles both pauses: clarifying questions and (optionally) search-plan approval. The
compiled graph and its MemorySaver/InMemoryStore live in st.cache_resource, so a paused
run survives Streamlit reruns and resumes on the same thread_id.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

# Streamlit Cloud: copy secrets into env vars before scout.config reads them
try:
    for k, v in st.secrets.items():
        if isinstance(v, str):
            os.environ.setdefault(k, v)
except Exception:  # noqa: BLE001 - no secrets file locally is fine
    pass

from scout import config, runner  # noqa: E402
from scout.graph import build_graph  # noqa: E402
from scout.llm import LLMProvider, ScriptedLLM, missing_llm_key  # noqa: E402
from scout.tools import AdzunaClient, FixtureJobsClient  # noqa: E402

st.set_page_config(page_title="Talent Market Scout", page_icon="🧭", layout="wide")

STYLE = """@import url('https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,400..800&family=IBM+Plex+Sans:ital,wght@0,400;0,500;0,600;1,400&display=swap');
:root { --ink:#172033; --mist:#EEF1F4; --cobalt:#2547D0; --contour:#C9D3E0; --muted:#55607A;
        --sage:#1F7A4D; --ochre:#B86F00; --brick:#B3261E; }
.stApp, .stApp p, .stApp label, .stApp input, .stApp textarea, .stApp button, .stApp li, .stApp td, .stApp th,
.stMarkdown, [data-testid="stMetricValue"], [data-testid="stMetricLabel"] { font-family: 'IBM Plex Sans', system-ui, sans-serif; }
.stApp h1, .stApp h2, .stApp h3, .stApp h4 { font-family: 'Bricolage Grotesque', 'IBM Plex Sans', sans-serif; letter-spacing: -0.01em; color: var(--ink); }
[data-testid="stIconMaterial"] { font-family: 'Material Symbols Rounded' !important; }
.block-container { max-width: 1040px; padding-top: 1.5rem; }
.stApp p, .stApp li { line-height: 1.6; }
.scout-head { position: relative; padding: 2.2rem 0 1.6rem; margin-bottom: .6rem; border-bottom: 1px solid var(--contour); overflow: hidden; }
.scout-head svg { position: absolute; right: -40px; top: -30px; width: 560px; height: 260px; opacity: .55; pointer-events: none; }
.scout-head h1 { font-size: 3.1rem; font-weight: 800; line-height: 1.02; margin: 0 0 .7rem; padding: 0; max-width: 12ch; }
.scout-head p { font-size: 1.06rem; color: var(--muted); max-width: 58ch; margin: 0; }
.stApp button[kind="primaryFormSubmit"], .stApp button[kind="primary"] { background: var(--cobalt); border: 0; font-weight: 600; border-radius: 6px; }
.stApp button[kind="primaryFormSubmit"]:hover, .stApp button[kind="primary"]:hover { background: #1B37A8; }
.stApp button:focus-visible { outline: 3px solid #8FA6F0; outline-offset: 2px; }
[data-testid="stForm"] { background: #FFFFFF; border: 1px solid var(--contour); border-radius: 10px; }
.gauge { background: #FFFFFF; border: 1px solid var(--contour); border-radius: 12px; padding: 1.5rem 1.6rem 1.3rem; margin: .8rem 0 1.4rem; }
.gauge .rating { font-family: 'Bricolage Grotesque', sans-serif; font-weight: 800; font-size: 3.4rem; line-height: 1; margin: 0; }
.gauge .rating.Favourable { color: var(--sage); } .gauge .rating.Competitive { color: var(--ochre); } .gauge .rating.Hard { color: var(--brick); }
.gauge .reason { color: var(--ink); margin: .6rem 0 1.1rem; max-width: 70ch; }
.track { position: relative; height: 14px; border-radius: 7px; display: flex; overflow: hidden; }
.track span { display: block; height: 100%; }
.z1 { background: #CFE6D9; } .z2 { background: #F3DEB8; } .z3 { background: #F1C9C5; }
.marker-wrap { position: relative; height: 0; }
.marker { position: absolute; top: -22px; width: 4px; height: 30px; background: var(--ink); border-radius: 2px; transform: translateX(-2px); }
.scale { display: flex; justify-content: space-between; color: var(--muted); font-size: .82rem; margin-top: .45rem; }
.scale b { color: var(--ink); font-weight: 600; }
@media (prefers-reduced-motion: no-preference) { .marker { animation: slide .9s cubic-bezier(.2,.8,.2,1) both; } }
@keyframes slide { from { opacity: 0; transform: translate(-2px, -10px); } }
.figures { display: grid; grid-template-columns: 1fr 1fr 2fr; gap: 0; border-top: 1px solid var(--contour); border-bottom: 1px solid var(--contour); margin: 1rem 0 1.2rem; }
.figures div { padding: .9rem 1rem .9rem 0; }
.figures div + div { padding-left: 1rem; border-left: 1px solid var(--contour); }
.figures .k { color: var(--muted); font-size: .85rem; margin: 0; }
.figures .v { font-family: 'Bricolage Grotesque', sans-serif; font-size: 1.7rem; font-weight: 700; margin: .1rem 0 0; color: var(--ink); line-height: 1.15; }
.figures .v.small { font-size: 1.15rem; }
.figures .note { color: var(--muted); font-size: .8rem; margin: .25rem 0 0; }
@media (max-width: 720px) { .figures { grid-template-columns: 1fr; } .figures div + div { border-left: 0; padding-left: 0; border-top: 1px solid var(--contour); } .scout-head h1 { font-size: 2.3rem; } .gauge .rating { font-size: 2.5rem; } }
.ins { border-left: 5px solid var(--contour); padding: .55rem 0 .55rem 1rem; margin: 0 0 .2rem; }
.ins.High { border-color: var(--sage); } .ins.Medium { border-color: var(--ochre); } .ins.Low { border-color: var(--brick); }
.ins p { margin: 0; color: var(--ink); }
.ins .meta { color: var(--muted); font-size: .84rem; margin-top: .2rem; }
.ins .meta strong { font-weight: 600; }
.ins.High .meta strong { color: var(--sage); } .ins.Medium .meta strong { color: var(--ochre); } .ins.Low .meta strong { color: var(--brick); }
.why { color: var(--muted); font-size: .9rem; margin: -.3rem 0 .4rem; }
.demo-note { background: #E4EAFB; color: #1B2F7A; border-radius: 8px; padding: .7rem 1rem; font-size: .92rem; margin-bottom: 1rem; }
"""
st.html(f"<style>{STYLE}</style>")  # CSS-only st.html is injected into the page without taking space

CONTOURS = """<svg viewBox="0 0 560 260" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" fill="none" stroke="#2547D0" stroke-width="1">
<path d="M40 210 C120 150 180 190 250 140 S390 60 520 90" opacity=".35"/>
<path d="M60 230 C140 175 200 215 270 165 S400 90 540 118" opacity=".3"/>
<path d="M20 185 C100 125 170 160 235 115 S380 30 500 62" opacity=".4"/>
<path d="M90 250 C170 200 230 240 300 190 S420 120 560 146" opacity=".22"/>
<path d="M0 160 C80 100 150 130 215 90 S370 0 480 34" opacity=".45"/>
<ellipse cx="420" cy="120" rx="46" ry="24" opacity=".5"/><ellipse cx="420" cy="120" rx="24" ry="11" opacity=".6"/>
<circle cx="420" cy="120" r="3" fill="#2547D0" stroke="none"/>
</svg>"""


@st.cache_resource
def get_graph():
    return build_graph()  # one checkpointer + store shared by all sessions of this server


def live_status(provider: str) -> tuple[bool, list[str]]:
    problems = []
    if not all(config.adzuna_credentials()):
        problems.append("Adzuna keys")
    if missing := missing_llm_key(provider):
        problems.append(missing)
    return not problems, problems


@st.cache_resource
def live_llm(provider: str):
    return LLMProvider.from_env(provider)


def make_context(mode: str, approve: bool, provider: str = "anthropic") -> config.ScoutContext:
    if mode == "live":
        app_id, app_key = config.adzuna_credentials()
        return config.ScoutContext(user_id=st.session_state.user_id, require_plan_approval=approve,
                                   llm=live_llm(provider), jobs=AdzunaClient(app_id, app_key))
    return config.ScoutContext(user_id=st.session_state.user_id, require_plan_approval=approve,
                               llm=ScriptedLLM(), jobs=FixtureJobsClient())


ss = st.session_state
ss.setdefault("user_id", f"user-{uuid.uuid4().hex[:8]}")
ss.setdefault("result", None)
ss.setdefault("request_text", "")

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.subheader("Settings")
    keyed = config.providers_with_keys()
    names = list(config.PROVIDERS)
    default_p = config.llm_settings().provider
    provider = st.selectbox("LLM provider", names, index=names.index(default_p),
                            format_func=lambda p: config.PROVIDERS[p]["label"] + ("" if p in keyed else " (no key set)"))
    live_ok, missing = live_status(provider)
    mode = st.radio("Data and model", ["live", "demo"], index=0 if live_ok else 1,
                    format_func=lambda m: "Live: Adzuna + LLM" if m == "live" else "Demo: sample data, rule-based model",
                    disabled=not live_ok)
    if not live_ok:
        st.caption(f"Live mode needs {', '.join(missing)} in the environment or Streamlit secrets. "
                   "Demo mode uses synthetic sample postings, so its figures are illustrative only.")
    approve = st.toggle("Let me review the search plan before fetching", value=False)
    ss.user_id = st.text_input("Your user id (remembers your currency)", ss.user_id)
    st.caption(f"Model: {config.llm_settings(provider).model if mode == 'live' else 'scripted rules (demo)'}")

# ------------------------------------------------------------------ header + form
st.markdown(f"""<div class="scout-head">{CONTOURS}
<h1>Talent Market Scout</h1>
<p>Name a role and a place. The agent asks about anything unclear, reads the live job postings,
and writes a market brief where every number points back to the postings behind it.</p></div>""", unsafe_allow_html=True)

with st.form("request"):
    c1, c2 = st.columns([3, 1])
    text = c1.text_input("Hiring request", placeholder="Data Analyst, Bangalore   or   Engineer, Texas")
    c2.write("")
    c2.write("")
    go = c2.form_submit_button("Scout the market", type="primary", use_container_width=True)
    with st.expander("Optional details"):
        d1, d2, d3 = st.columns(3)
        seniority = d1.selectbox("Seniority", ["", "junior", "mid", "senior", "lead"])
        work_mode = d2.selectbox("Work mode", ["", "onsite", "hybrid", "remote"])
        currency = d3.selectbox("Report pay in", ["", "INR", "USD", "GBP", "EUR", "CAD", "AUD", "SGD"])

if go:
    if not text.strip():
        st.warning("Enter a role and a location, for example “Data Analyst, Bangalore”.")
    else:
        request = text.strip()
        overrides = {"seniority": seniority, "work_mode": work_mode, "currency": currency}
        ss.ctx_args = (mode, approve, provider)
        ss.request_text = request
        with st.status("Reading the market…", expanded=True) as s:
            ss.result = runner.start(get_graph(), request, make_context(mode, approve, provider), overrides=overrides,
                                     on_step=lambda m: s.write("✓ " + m))
            s.update(label="Paused for your input" if ss.result.paused else "Brief ready", state="complete")

res = ss.result

# ------------------------------------------------------------------ pauses
if res is not None and res.paused:
    payload = res.interrupt
    ctx = make_context(*ss.ctx_args)
    if payload["type"] == "clarification":
        st.subheader("A few questions before I search")
        st.caption(f"{payload['reasoning']}  (round {payload['round']} of {payload['max_rounds']})")
        with st.form("clarify"):
            answers = []
            for i, q in enumerate(payload["questions"]):
                st.markdown(f"**{q['question']}**")
                st.markdown(f"<div class='why'>{q['why']}</div>", unsafe_allow_html=True)
                if q.get("options"):
                    pick = st.radio("Suggested answers", q["options"] + ["Other"], key=f"r{res.thread_id}{payload['round']}{i}",
                                    horizontal=True, label_visibility="collapsed")
                    other = st.text_input("Your answer", key=f"o{res.thread_id}{payload['round']}{i}",
                                          placeholder="Type your own answer", label_visibility="collapsed")
                    answers.append(other if pick == "Other" else pick)
                else:
                    answers.append(st.text_input("Your answer", key=f"t{res.thread_id}{payload['round']}{i}"))
            if st.form_submit_button("Continue with these answers", type="primary"):
                with st.status("Resuming with your answers…", expanded=True) as s:
                    ss.result = runner.resume(get_graph(), res.thread_id, answers, ctx, on_step=lambda m: s.write("✓ " + m))
                st.rerun()
    elif payload["type"] == "plan_approval":
        st.subheader("Review the search plan")
        plan = payload["plan"]
        with st.form("plan"):
            titles = st.text_area("Job titles to search (one per line)", "\n".join(plan["title_variants"]))
            c1, c2, c3, c4 = st.columns(4)
            where = c1.text_input("Location", plan["location"])
            country = c2.text_input("Country code", plan["country_code"])
            days = c3.number_input("Posted within (days)", 1, 180, plan["max_days_old"])
            target = c4.number_input("Target postings", 10, 400, plan["target_postings"])
            st.caption(plan.get("rationale", ""))
            if st.form_submit_button("Approve and fetch postings", type="primary"):
                edits = {}
                new_titles = [t.strip() for t in titles.splitlines() if t.strip()]
                if new_titles != plan["title_variants"]:
                    edits["title_variants"] = new_titles
                for k, v in {"location": where, "country_code": country.strip().lower(), "max_days_old": int(days),
                             "target_postings": int(target)}.items():
                    if v != plan[k]:
                        edits[k] = v
                with st.status("Fetching and analysing postings…", expanded=True) as s:
                    ss.result = runner.resume(get_graph(), res.thread_id, {"approved": True, "edits": edits}, ctx,
                                              on_step=lambda m: s.write("✓ " + m))
                st.rerun()

# ------------------------------------------------------------------ brief
if res is not None and not res.paused and res.brief:
    b = res.brief
    o = b.hiring_outlook
    lo, hi = config.OUTLOOK_FAVOURABLE_MAX, config.OUTLOOK_COMPETITIVE_MAX
    pos = max(0, min(100, o.score))
    st.markdown(f"""<div class="gauge">
<p class="rating {o.rating.split()[0]}">{o.rating}</p>
<p class="reason">{o.reason}</p>
<div class="track" role="img" aria-label="Market pressure {o.score} out of 100">
<span class="z1" style="width:{lo}%"></span><span class="z2" style="width:{hi - lo}%"></span><span class="z3" style="width:{100 - hi}%"></span></div>
<div class="marker-wrap"><div class="marker" style="left:{pos}%"></div></div>
<div class="scale"><span>Favourable</span><span>Market pressure <b>{o.score}</b> of 100</span><span>Hard to fill</span></div>
</div>""", unsafe_allow_html=True)
    st.write(b.summary)
    n = b.run_notes
    sb = b.recommendations.salary_band
    band = f"{sb.currency} {sb.min:,.0f} to {sb.max:,.0f}" if sb else "Not enough pay data"
    band_note = (f"Annual, {'employer-disclosed' if sb.basis == 'disclosed' else 'Adzuna estimates'}, "
                 f"{sb.sample_size} postings") if sb else b.recommendations.salary_note
    st.markdown(f"""<div class="figures">
<div><p class="k">Postings analysed</p><p class="v">{n.postings_analysed}</p><p class="note">Broadened {n.retries_used} of 2 times</p></div>
<div><p class="k">Advertise as</p><p class="v small">{b.recommendations.job_title}</p></div>
<div><p class="k">Salary band, middle 50%</p><p class="v small">{band}</p><p class="note">{band_note}</p></div>
</div>""", unsafe_allow_html=True)
    if "fixtures" in n.data_source:
        st.markdown("<div class='demo-note'>Demo mode: these figures come from synthetic sample postings, not live Adzuna data.</div>",
                    unsafe_allow_html=True)

    t1, t2, t3, t4 = st.tabs(["Insights", "Full brief", "Run notes", "JSON"])
    with t1:
        for ins in b.insights:
            st.markdown(f"<div class='ins {ins.confidence}'><p>{ins.text}</p>"
                        f"<p class='meta'><strong>{ins.confidence} confidence</strong>, based on {ins.posting_count} postings</p></div>",
                        unsafe_allow_html=True)
            if ins.evidence_ids:
                with st.expander(f"Show the {len(ins.evidence_ids)} posting ids"):
                    st.write(", ".join(ins.evidence_ids[:80]) + (" …" if len(ins.evidence_ids) > 80 else ""))
        st.markdown("**Lead the job description with:** " + (", ".join(b.recommendations.top_skills) or "not enough skill data"))
    with t2:
        st.markdown(res.markdown)
    with t3:
        st.json(n.model_dump(), expanded=False)
    with t4:
        st.json(json.loads(b.model_dump_json()), expanded=False)
    d1, d2 = st.columns(2)
    slug = "".join(c if c.isalnum() else "_" for c in f"{b.request.role}_{b.request.location}").lower()
    d1.download_button("Download Markdown", res.markdown, file_name=f"brief_{slug}.md", use_container_width=True)
    d2.download_button("Download JSON", b.model_dump_json(indent=2), file_name=f"brief_{slug}.json", use_container_width=True)
