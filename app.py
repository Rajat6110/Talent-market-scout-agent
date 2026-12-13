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

st.markdown("""
<style>
.block-container {max-width: 1100px; padding-top: 2rem;}
.outlook {border-radius: 10px; padding: 1.1rem 1.4rem; margin: .4rem 0 1.2rem; color: #fff;}
.outlook h2 {margin: 0; font-size: 2rem; color: #fff;}
.outlook p {margin: .35rem 0 0; opacity: .95;}
.o-Favourable {background: #15803D;} .o-Competitive {background: #B45309;} .o-Hard {background: #B91C1C;}
.conf {font-weight: 600; padding: 1px 8px; border-radius: 999px; font-size: .8rem; color: #fff;}
.c-High {background: #15803D;} .c-Medium {background: #B45309;} .c-Low {background: #B91C1C;}
.why {color: #5B6478; font-size: .88rem; margin-top: -.4rem;}
</style>""", unsafe_allow_html=True)


@st.cache_resource
def get_graph():
    return build_graph()  # one checkpointer + store shared by all sessions of this server


def live_status() -> tuple[bool, list[str]]:
    problems = []
    if not all(config.adzuna_credentials()):
        problems.append("Adzuna keys")
    if missing_llm_key(config.LLM_MODEL):
        problems.append(missing_llm_key(config.LLM_MODEL))
    return not problems, problems


@st.cache_resource
def live_llm():
    return LLMProvider.from_env()


def make_context(mode: str, approve: bool) -> config.ScoutContext:
    if mode == "live":
        app_id, app_key = config.adzuna_credentials()
        return config.ScoutContext(user_id=st.session_state.user_id, require_plan_approval=approve,
                                   llm=live_llm(), jobs=AdzunaClient(app_id, app_key))
    return config.ScoutContext(user_id=st.session_state.user_id, require_plan_approval=approve,
                               llm=ScriptedLLM(), jobs=FixtureJobsClient())


ss = st.session_state
ss.setdefault("user_id", f"user-{uuid.uuid4().hex[:8]}")
ss.setdefault("result", None)
ss.setdefault("request_text", "")

# ------------------------------------------------------------------ sidebar
live_ok, missing = live_status()
with st.sidebar:
    st.subheader("Settings")
    mode = st.radio("Data and model", ["live", "demo"], index=0 if live_ok else 1,
                    format_func=lambda m: "Live: Adzuna + LLM" if m == "live" else "Demo: sample data, rule-based model",
                    disabled=not live_ok)
    if not live_ok:
        st.caption(f"Live mode needs {', '.join(missing)} in the environment or Streamlit secrets. "
                   "Demo mode uses synthetic sample postings, so its figures are illustrative only.")
    approve = st.toggle("Let me review the search plan before fetching", value=False)
    ss.user_id = st.text_input("Your user id (remembers your currency)", ss.user_id)
    st.caption(f"Model: {config.LLM_MODEL if mode == 'live' else 'scripted rules'}")

# ------------------------------------------------------------------ header + form
st.title("Talent Market Scout")
st.write("Describe a hiring request. The agent asks if anything is unclear, pulls real postings, "
         "and writes a market brief where every number links back to the postings behind it.")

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
        extras = [x for x in [seniority and f"{seniority} level", work_mode, currency and f"pay in {currency}"] if x]
        request = text.strip() + (f" ({', '.join(extras)})" if extras else "")
        ss.ctx_args = (mode, approve)
        ss.request_text = request
        with st.status("Running the agent…", expanded=False) as s:
            ss.result = runner.start(get_graph(), request, make_context(mode, approve))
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
                with st.spinner("Resuming…"):
                    ss.result = runner.resume(get_graph(), res.thread_id, answers, ctx)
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
                with st.spinner("Fetching and analysing postings…"):
                    ss.result = runner.resume(get_graph(), res.thread_id, {"approved": True, "edits": edits}, ctx)
                st.rerun()

# ------------------------------------------------------------------ brief
if res is not None and not res.paused and res.brief:
    b = res.brief
    o = b.hiring_outlook
    st.markdown(f"<div class='outlook o-{o.rating.split()[0]}'><h2>{o.rating}</h2><p>{o.reason}</p></div>",
                unsafe_allow_html=True)
    st.write(b.summary)
    n = b.run_notes
    sb = b.recommendations.salary_band
    m = st.columns([1, 1, 2])
    m[0].metric("Postings analysed", n.postings_analysed)
    m[1].metric("Broadening rounds", f"{n.retries_used} of 2")
    band = (f"{sb.currency} {sb.min:,.0f} – {sb.max:,.0f} a year "
            f"({'employer-disclosed' if sb.basis == 'disclosed' else 'Adzuna estimates'}, {sb.sample_size} postings)") if sb \
        else "Not enough pay data for a band"
    m[2].markdown(f"**Advertise as:** {b.recommendations.job_title}  \n**Salary band:** {band}  \n"
                  f"<span class='why'>{b.recommendations.salary_note}</span>", unsafe_allow_html=True)
    if "fixtures" in n.data_source:
        st.info("Demo mode: these figures come from synthetic sample postings, not live Adzuna data.")

    t1, t2, t3, t4 = st.tabs(["Insights", "Full brief", "Run notes", "JSON"])
    with t1:
        for ins in b.insights:
            st.markdown(f"<span class='conf c-{ins.confidence}'>{ins.confidence}</span> &nbsp;{ins.text}", unsafe_allow_html=True)
            with st.expander(f"{ins.posting_count} postings behind this · {ins.dimension}"):
                st.write(", ".join(ins.evidence_ids[:60]) + (" …" if len(ins.evidence_ids) > 60 else ""))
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
