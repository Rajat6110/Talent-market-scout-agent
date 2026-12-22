// Talent Market Scout front end: plain JavaScript, no build step.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = (n) => Number(n).toLocaleString("en-US", { maximumFractionDigits: 0 });

  const form = $("#request-form"), go = $("#go"), statusEl = $("#status");
  const pauseEl = $("#pause"), briefEl = $("#brief"), stepsEl = $("#steps"), workEl = $("#work");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let threadId = null, cfg = null;
  const userId = localStorage.getItem("scout-user") || (() => {
    const id = "web-" + Math.random().toString(36).slice(2, 10); localStorage.setItem("scout-user", id); return id;
  })();

  function setStatus(text, kind = "") { statusEl.textContent = text; statusEl.className = "status " + kind; }
  function setSteps(current, skipped = []) {
    const order = ["request", "questions", "plan", "brief"];
    const ci = order.indexOf(current);
    stepsEl.querySelectorAll("li").forEach((li) => {
      const i = order.indexOf(li.dataset.step);
      li.className = skipped.includes(li.dataset.step) ? "skipped" : i < ci ? "done" : i === ci ? "current" : "";
    });
  }
  let sawQuestions = false;

  async function api(path, body) {
    const res = await fetch(path, { method: body ? "POST" : "GET", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `Request failed (${res.status})`);
    return data;
  }

  // ---------- visitor keys: kept in sessionStorage (this tab only), sent with each run
  const keyFields = { adzuna_app_id: "#k-adzuna-id", adzuna_app_key: "#k-adzuna-key", llm_api_key: "#k-llm" };
  const keyStoreName = () => "scout-key-" + ($("#provider").value || "llm");
  function loadKeys() {
    $("#k-adzuna-id").value = sessionStorage.getItem("scout-key-adzuna-id") || "";
    $("#k-adzuna-key").value = sessionStorage.getItem("scout-key-adzuna-key") || "";
    $("#k-llm").value = sessionStorage.getItem(keyStoreName()) || "";
    const prov = cfg?.providers.find((p) => p.id === $("#provider").value);
    $("#k-llm-label").textContent = prov ? `${prov.label.replace(/ \(.*\)$/, "")} API key` : "Model API key";
  }
  function saveKeys() {
    sessionStorage.setItem("scout-key-adzuna-id", $("#k-adzuna-id").value.trim());
    sessionStorage.setItem("scout-key-adzuna-key", $("#k-adzuna-key").value.trim());
    sessionStorage.setItem(keyStoreName(), $("#k-llm").value.trim());
  }
  function typedKeys() {
    const k = {};
    for (const [name, sel] of Object.entries(keyFields)) { const v = $(sel).value.trim(); if (v) k[name] = v; }
    return Object.keys(k).length ? k : null;
  }
  function keysComplete() {
    const k = typedKeys() || {};
    const prov = cfg?.providers.find((p) => p.id === $("#provider").value);
    const adzuna = (k.adzuna_app_id && k.adzuna_app_key) || cfg?.adzuna_ready;
    const llm = k.llm_api_key || prov?.has_key;
    return Boolean(adzuna && llm);
  }
  ["#k-adzuna-id", "#k-adzuna-key", "#k-llm"].forEach((sel) => $(sel).addEventListener("input", () => { saveKeys(); updateNote(); }));
  $("#k-clear").addEventListener("click", () => {
    Object.keys(sessionStorage).filter((k) => k.startsWith("scout-key-")).forEach((k) => sessionStorage.removeItem(k));
    loadKeys(); updateNote();
  });

  // ---------- long-term memory: what the LangGraph Store remembers for this browser's user id
  const COUNTRY = { in: "India", gb: "United Kingdom", us: "United States", ca: "Canada", au: "Australia", de: "Germany",
    fr: "France", nl: "Netherlands", sg: "Singapore", nz: "New Zealand", za: "South Africa", br: "Brazil", it: "Italy",
    es: "Spain", pl: "Poland", at: "Austria", be: "Belgium", ch: "Switzerland", mx: "Mexico" };
  async function loadMemory() {
    const el = $("#memory-note");
    try {
      const { prefs } = await api(`/api/prefs/${encodeURIComponent(userId)}`);
      const bits = [];
      if (prefs.currency) bits.push(`pay in ${prefs.currency}`);
      if (prefs.country_code) bits.push(`default country ${COUNTRY[prefs.country_code] || prefs.country_code.toUpperCase()}`);
      if (!bits.length) { el.hidden = true; return; }
      el.innerHTML = `Remembered from your earlier runs: ${esc(bits.join(", "))}. <button type="button" class="linkish" id="forget-prefs">Forget</button>`;
      el.hidden = false;
      $("#forget-prefs").addEventListener("click", async () => {
        await fetch(`/api/prefs/${encodeURIComponent(userId)}`, { method: "DELETE" }); loadMemory();
      });
    } catch { el.hidden = true; }
  }

  // ---------- config: providers and live/demo availability
  async function loadConfig() {
    cfg = await api("/api/config");
    const sel = $("#provider");
    sel.innerHTML = cfg.providers.map((p) =>
      `<option value="${p.id}" ${p.id === cfg.default_provider ? "selected" : ""}>${esc(p.label)}</option>`).join("");
    if (!cfg.providers.some((p) => p.has_key) && cfg.providers.some((p) => p.id === "gemini")) sel.value = "gemini";
    loadKeys();
    if (cfg.live_available || keysComplete()) form.querySelector('input[value="live"]').checked = true;
    updateNote();
  }
  function updateNote() {
    const mode = form.mode.value, prov = cfg?.providers.find((p) => p.id === $("#provider").value);
    let note = "";
    if (mode === "demo") {
      note = "Demo data uses synthetic sample postings and a rule-based model, so figures are illustrative only.";
      if (!cfg?.live_available) note += " For live data, add keys under 'Use your own keys'.";
    } else if (!keysComplete()) {
      note = "Live data needs an Adzuna app ID and key and a key for the chosen model. Add them under 'Use your own keys'.";
      $("#keys-box").open = true;
    } else if ($("#k-adzuna-id").value.trim().length > $("#k-adzuna-key").value.trim().length && $("#k-adzuna-key").value.trim()) {
      note = "The Adzuna app ID and app key look swapped: the ID is the short one (about 8 characters), the key is the long one.";
    } else if (prov) note = `Live: Adzuna postings, ${String(prov.model).replace(/^[a-z_]+:/, "")}.`;
    $("#mode-note").textContent = note;
    $("#provider").disabled = mode === "demo";
  }
  form.addEventListener("change", (e) => { if (e.target.id === "provider") loadKeys(); updateNote(); });

  // ---------- start
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("#request").value.trim();
    if (!text) return;
    const request = text;
    threadId = null; pauseEl.innerHTML = "";
    pauseEl.hidden = true; briefEl.hidden = true; sawQuestions = false;
    workEl.hidden = false; workEl.classList.remove("finished");
    setSteps("request");
    await run(() => api("/api/runs", { request, mode: form.mode.value, provider: $("#provider").value, approve_plan: $("#approve").checked, user_id: userId,
      seniority: $("#seniority").value || null, work_mode: $("#workmode").value || null, currency: $("#currency").value || null,
      keys: form.mode.value === "live" ? typedKeys() : null }),
      "Reading the market");
  });

  const elapsedEl = document.createElement("p"), progressEl = document.createElement("ul");
  elapsedEl.className = "elapsed"; progressEl.className = "progress";
  statusEl.after(elapsedEl, progressEl);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  async function run(call, busyText) {
    go.disabled = true; setStatus(busyText, "busy"); progressEl.innerHTML = ""; elapsedEl.textContent = "";
    pauseEl.hidden = true;
    window.scene.setRun("search");
    workEl.scrollIntoView({ block: "start" });
    const t0 = Date.now();
    try {
      let data = await call();
      while (data.status === "running") {
        await sleep(700);
        data = await api(`/api/runs/${data.thread_id}`);
        data.steps.slice(progressEl.children.length).forEach((s) => progressEl.insertAdjacentHTML("beforeend", `<li>${esc(s)}</li>`));
        elapsedEl.textContent = `${Math.round((Date.now() - t0) / 1000)} seconds so far`;
      }
      if (data.status === "error") throw new Error("The run failed: " + data.error);
      window.scene.setRun(data.status === "needs_input" ? "ask" : "done");
      handle(data);
    } catch (err) {
      window.scene.setRun("ask"); setStatus(err.message, "error");   // a still city behind the message
      if (threadId && pauseEl.innerHTML) pauseEl.hidden = false;      // keep typed answers so they can be sent again
    } finally { go.disabled = false; elapsedEl.textContent = ""; }
  }

  function handle(data) {
    threadId = data.thread_id;
    if (data.status === "needs_input") {
      const p = data.interrupt;
      progressEl.innerHTML = "";
      if (p.type === "clarification") { sawQuestions = true; renderQuestions(p); }
      else if (p.type === "plan_approval") renderPlan(p);
      return;
    }
    pauseEl.hidden = true; pauseEl.innerHTML = "";
    workEl.classList.add("finished");
    progressEl.innerHTML = "";
    setSteps("brief", [...(sawQuestions ? [] : ["questions"]), ...($("#approve").checked ? [] : ["plan"])]);
    setStatus("");
    renderBrief(data.brief, data.markdown);
    loadMemory().finally(() => briefEl.scrollIntoView({ block: "start" }));   // again once the note above has settled
  }

  // ---------- pause 1: clarifying questions
  function renderQuestions(p) {
    setSteps("questions");
    setStatus("");
    pauseEl.innerHTML = `
      <h2>A few questions before I search</h2>
      <p class="sub">${esc(p.reasoning)} Round ${p.round} of ${p.max_rounds}.</p>
      <form id="qform">
        ${p.questions.map((q, i) => `
          <div class="q">
            <h3 id="q${i}">${esc(q.question)}</h3>
            <p class="why">${esc(q.why)}</p>
            ${q.options?.length ? `<div class="chips" role="group" aria-labelledby="q${i}">
              ${q.options.map((o) => `<button type="button" class="chip" data-q="${i}" aria-pressed="false">${esc(o)}</button>`).join("")}</div>` : ""}
            <input type="text" id="a${i}" aria-labelledby="q${i}" placeholder="${q.options?.length ? "Or type your own answer" : "Your answer"}">
          </div>`).join("")}
        <div class="actions"><button type="submit" class="primary">Continue with these answers</button></div>
      </form>`;
    pauseEl.hidden = false;
    pauseEl.querySelectorAll(".chip").forEach((chip) => chip.addEventListener("click", () => {
      const i = chip.dataset.q;
      pauseEl.querySelectorAll(`.chip[data-q="${i}"]`).forEach((c) => c.setAttribute("aria-pressed", String(c === chip)));
      $(`#a${i}`).value = chip.textContent;
    }));
    $("#qform").addEventListener("submit", (e) => {
      e.preventDefault();
      const answers = p.questions.map((_, i) => $(`#a${i}`).value.trim());
      run(() => api(`/api/runs/${threadId}/resume`, { answer: answers }), "Picking up with your answers");
    });
    $("#a0")?.focus({ preventScroll: true });
  }

  // ---------- pause 2: search plan approval
  function renderPlan(p) {
    setSteps("plan", sawQuestions ? [] : ["questions"]);
    setStatus("");
    const plan = p.plan;
    pauseEl.innerHTML = `
      <h2>Review the search plan</h2>
      <p class="sub">${esc(plan.rationale || "Nothing has been fetched yet. Edit anything you want changed.")}</p>
      <form id="pform">
        <div class="plan-grid">
          <label class="wide">Job titles to search, one per line<textarea id="p-titles">${esc(plan.title_variants.join("\n"))}</textarea></label>
          <label>Location<input id="p-loc" value="${esc(plan.location)}" placeholder="Whole country"></label>
          <label>Country code<input id="p-cc" value="${esc(plan.country_code)}" maxlength="2"></label>
          <label>Posted within (days)<input id="p-days" type="number" min="1" max="180" value="${plan.max_days_old}"></label>
          <label>Target postings<input id="p-target" type="number" min="10" max="400" value="${plan.target_postings}"></label>
        </div>
        <div class="actions"><button type="submit" class="primary">Approve and fetch postings</button></div>
      </form>`;
    pauseEl.hidden = false;
    $("#pform").addEventListener("submit", (e) => {
      e.preventDefault();
      const edits = {};
      const titles = $("#p-titles").value.split("\n").map((t) => t.trim()).filter(Boolean);
      if (titles.join("|") !== plan.title_variants.join("|")) edits.title_variants = titles;
      const fields = { location: $("#p-loc").value.trim(), country_code: $("#p-cc").value.trim().toLowerCase(),
        max_days_old: Number($("#p-days").value), target_postings: Number($("#p-target").value) };
      for (const [k, v] of Object.entries(fields)) if (v !== plan[k]) edits[k] = v;
      run(() => api(`/api/runs/${threadId}/resume`, { answer: { approved: true, edits } }), "Fetching and analysing postings");
    });
  }

  // ---------- brief
  const SYM = { INR: "₹", USD: "$", GBP: "£", EUR: "€", AUD: "A$", CAD: "C$", SGD: "S$", NZD: "NZ$" };
  function money(v, cur) {           // ₹7.7 L, ₹1.2 Cr, $145k, £52k
    if (v == null) return "n/a";
    const s = SYM[cur] || cur + " ";
    if (cur === "INR") return v >= 1e7 ? `${s}${(v / 1e7).toFixed(1)} Cr` : `${s}${(v / 1e5).toFixed(1).replace(/\.0$/, "")} L`;
    if (v >= 1e6) return `${s}${(v / 1e6).toFixed(1)}M`;
    return v >= 1e3 ? `${s}${Math.round(v / 1e3)}k` : `${s}${Math.round(v)}`;
  }
  function ratio(share) {            // 0.43 -> "4 in 10", 0.32 -> "1 in 3"
    if (share >= 0.95) return "almost all";
    if (share < 0.05) return "very few";
    let best = null;
    for (const d of [2, 3, 4, 5, 10]) {
      const k = Math.round(share * d), err = Math.abs(share - k / d);
      if (k >= 1 && (!best || err < best.err - 0.015)) best = { k, d, err };
    }
    return `${best.k} in ${best.d}`;
  }
  const OUTLOOK_PLAIN = {
    Favourable: "Plenty of talent compared with demand. Standard pay and a clear ad should be enough.",
    Competitive: "Many employers are chasing the same people. Expect to compete on pay and on how clear your ad is.",
    "Hard to fill": "Scarce talent or heavy demand. Expect a longer search or a pay premium.",
  };

  function renderBrief(b, markdown) {
    const o = b.hiring_outlook, n = b.run_notes, rec = b.recommendations, sb = rec.salary_band, req = b.request;
    const demo = n.data_source.includes("fixtures");
    const zone = o.rating === "Favourable" ? 0 : o.rating === "Competitive" ? 1 : 2;
    const pin = Math.max(0, Math.min(100, o.score));
    const byScore = zone === (o.score < 35 ? 0 : o.score < 72 ? 1 : 2);     // under 10 postings the rating is scarcity, not score
    const pay = sb ? `<div class="kf-value">${money(sb.median ?? (sb.min + sb.max) / 2, sb.currency)} <small>a year</small></div>
        ${payBand(sb)}
        <p class="kf-note">Half of offers fall in this range${sb.basis === "predicted" ? " (Adzuna estimates)" : ""}</p>`
      : `<div class="kf-value text">Not enough data</div><p class="kf-note">${esc(rec.salary_note)}</p>`;
    const days = n.days_searched ? `, last ${n.days_searched} days` : "";
    briefEl.innerHTML = `<div class="wrap">
      <div class="brief-head"><h2>${esc(req.role)}${req.location ? ` in ${esc(req.location)}` : ""}</h2>${demo ? `<span class="tag-demo">Demo data, not real figures</span>` : ""}</div>
      <div class="verdict">
        <div><p class="label">Hiring outlook</p>
          <div class="rating ${o.rating.split(" ")[0]}">${esc(o.rating)}</div></div>
        <p class="plain">${esc(OUTLOOK_PLAIN[o.rating] || o.reason)}</p>
        <div class="long">
          ${byScore ? lamps(o, zone, pin) : `<p class="kf-note">Rated on scarcity: ${n.postings_analysed ? `only ${n.postings_analysed} relevant posting${n.postings_analysed === 1 ? "" : "s"}, too few for the market pressure score to decide.` : "no relevant postings were found."}</p>`}
          <p class="kf-note">Market pressure ${o.score} of 100. ${esc(o.reason.replace(/\s*\(pressure score[^)]*\)/i, ""))}</p>
        </div>
      </div>
      <div class="keyfacts">
        <div><div class="kf-label">Open roles found</div><div class="kf-value">${n.postings_analysed}</div>
          <p class="kf-note">${n.distinct_employers ? `from ${n.distinct_employers} employers` : "relevant postings"}${days}${n.retries_used ? `, search widened ${n.retries_used}×` : ""}</p></div>
        <div><div class="kf-label">Typical pay</div>${pay}</div>
        <div><div class="kf-label">Advertise as</div><div class="kf-value text">${esc(rec.job_title)}</div><p class="kf-note">the most common real job title</p></div>
      </div>
      ${problemsHtml(n)}
      ${skillBars(rec, n.postings_analysed)}
      <p class="summary-line">${esc(b.summary)}</p>
      <div class="tabs" role="tablist" aria-label="Parts of the brief">
        ${["What we found", "Sources", "Run notes", "Full brief", "JSON"].map((t, i) =>
          `<button role="tab" id="tab${i}" aria-controls="panel${i}" aria-selected="${i === 0}" tabindex="${i ? -1 : 0}" data-tab="${i}">${t}</button>`).join("")}
      </div>
      ${[findingsHtml(b), sourcesHtml(b), notesHtml(n), `<pre tabindex="0">${esc(markdown)}</pre>`, `<pre tabindex="0">${esc(JSON.stringify(b, null, 2))}</pre>`].map((html, i) =>
        `<div class="tabpanel" role="tabpanel" id="panel${i}" aria-labelledby="tab${i}" data-panel="${i}" ${i ? "hidden" : ""}>${html}</div>`).join("")}
      <div class="downloads">
        <button class="ghost" id="dl-md">Download Markdown</button>
        <button class="ghost" id="dl-json">Download JSON</button>
        <button class="ghost" id="again">Scout another market</button>
      </div></div>`;
    briefEl.hidden = false;
    const tabs = [...briefEl.querySelectorAll(".tabs button")];
    const pick = (btn) => {
      tabs.forEach((x) => { x.setAttribute("aria-selected", String(x === btn)); x.tabIndex = x === btn ? 0 : -1; });
      briefEl.querySelectorAll(".tabpanel").forEach((p) => { p.hidden = p.dataset.panel !== btn.dataset.tab; });
    };
    tabs.forEach((btn, i) => {
      btn.addEventListener("click", () => pick(btn));
      btn.addEventListener("keydown", (e) => {
        const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
        if (step) { const next = tabs[(i + step + tabs.length) % tabs.length]; pick(next); next.focus(); }
      });
    });
    const bars = briefEl.querySelector(".skillbars");
    new IntersectionObserver((seen, io) => seen.forEach((e) => { if (e.isIntersecting) { bars.classList.add("seen"); io.disconnect(); } }), { threshold: 0.2 }).observe(bars);
    $("#again").addEventListener("click", newRequest);
    const slug = `${req.role}_${req.location}`.toLowerCase().replace(/[^a-z0-9]+/g, "_");
    $("#dl-md").addEventListener("click", () => download(`brief_${slug}.md`, markdown, "text/markdown"));
    $("#dl-json").addEventListener("click", () => download(`brief_${slug}.json`, JSON.stringify(b, null, 2), "application/json"));
    briefEl.scrollIntoView({ block: "start" });
  }

  /** Market pressure as a street of 100 lamps, lit up to the score. */
  function lamps(o, zone, pin) {
    const score = Math.round(pin), colour = ["var(--good)", "var(--warn)", "var(--bad)"];
    return `<div class="lamps" style="--c:${colour[zone]}" role="img" aria-label="Market pressure ${o.score} of 100: ${esc(o.rating)}">
        ${Array.from({ length: 100 }, (_, i) => `<i class="${i < score ? "lit" : ""}${i === score - 1 ? " end" : ""}" style="--i:${i}"></i>`).join("")}</div>
      <div class="zones" aria-hidden="true">${["Favourable", "Competitive", "Hard to fill"].map((z, i) => `<span class="${i === zone ? "on" : ""}">${z}</span>`).join("")}</div>`;
  }

  /** The middle half of offers, with the median marked where it really falls. */
  function payBand(sb) {
    const at = sb.median != null && sb.max > sb.min ? Math.max(0, Math.min(100, ((sb.median - sb.min) / (sb.max - sb.min)) * 100)) : null;
    return `<div class="band"><div class="rail">${at == null ? "" : `<span class="mid" style="left:${at.toFixed(1)}%" title="Median"></span>`}</div>
      <div class="ends"><span>${money(sb.min, sb.currency)}</span><span>${money(sb.max, sb.currency)}</span></div></div>`;
  }

  function skillBars(rec, total) {
    const rows = rec.skill_shares?.length ? rec.skill_shares
      : rec.top_skills.map((name) => ({ name, share: null }));
    if (!rows.length) return `<div class="skillbars"><h3>Skills to lead the job ad with</h3><p class="kf-note">Not enough skill data in these postings.</p></div>`;
    return `<div class="skillbars"><h3>Skills to lead the job ad with</h3>
      ${rows.map((r, i) => `<div class="bar-row"><span class="name">${esc(r.name)}</span>
        <div class="bar" role="img" aria-label="${esc(r.name)}: ${r.count ?? ""} of ${total} postings"><i style="width:${Math.round((r.share ?? 0) * 100)}%;animation-delay:${(i * 0.09).toFixed(2)}s"></i></div>
        <span class="count" title="${r.count ?? ""} of ${total} postings">${r.share != null ? `${ratio(r.share)} ads` : ""}</span></div>`).join("")}
    </div>`;
  }

  function problemsHtml(n) {
    const bad = n.warnings.filter((w) => /LLM call failed|LLM unavailable|Jobs API|credentials|refused|unavailable/i.test(w));
    if (!bad.length) return "";
    const busy = bad.every((w) => /503|UNAVAILABLE|high demand|overloaded|unavailable for the rest/i.test(w));
    const jobs = bad.some((w) => /Jobs API|Adzuna/i.test(w));
    if (busy && !jobs) {
      return `<div class="problem-note soft"><b>The AI model was busy, so ${bad.length === 1 ? "one step" : "some steps"} used the built-in rules.</b>
        Every number still comes from the real postings; only some wording is simpler. Running again usually gets the full version.
        <details><summary>Details</summary><ul>${bad.slice(0, 4).map((w) => `<li>${esc(w)}</li>`).join("")}</ul></details></div>`;
    }
    return `<div class="problem-note"><b>Some steps did not work, so parts of this brief use simple rules or partial data.</b>
      <ul>${bad.slice(0, 4).map((w) => `<li>${esc(w)}</li>`).join("")}</ul>
      ${jobs ? "Check the Adzuna app ID and key, then run again." : "Check the model key, or try again in a minute."}</div>`;
  }

  function findingsHtml(b) {
    return b.insights.map((ins) => `
      <div class="finding">
        <div>
          <h4>${esc(ins.headline || ins.text)}</h4>
          ${ins.meaning ? `<p>${esc(ins.meaning)}</p>` : ""}
          ${ins.headline ? `<p class="detail">${esc(ins.text)}</p>` : ""}
        </div>
        <span class="conf ${ins.confidence}" title="Based on ${ins.posting_count} postings">${ins.confidence} confidence</span>
        ${ins.evidence_ids.length ? `<details><summary>Show the ${ins.evidence_ids.length} postings behind this</summary><p>${esc(ins.evidence_ids.join(", "))}</p></details>` : ""}
      </div>`).join("");
  }

  function sourcesHtml(b) {
    if (!b.sources.length) return `<p class="k">No postings to show.</p>`;
    return `<div class="table-scroll"><table><thead><tr><th>Posting</th><th>Company</th><th>Location</th><th>Posted</th><th>Pay</th></tr></thead><tbody>
      ${b.sources.map((s) => `<tr><td>${s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>` : esc(s.title)}<br><span class="k">${esc(s.id)}</span></td>
        <td>${esc(s.company)}</td><td>${esc(s.location)}</td><td>${esc(s.created || "")}</td><td>${esc(s.salary || "Not stated")}</td></tr>`).join("")}
      </tbody></table></div>`;
  }

  function notesHtml(n) {
    const list = (arr) => arr.length ? `<ul>${arr.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : `<p class="k">None.</p>`;
    return `<div class="notes">
      <h3>Questions asked</h3>
      ${n.questions_and_answers.length ? `<ul>${n.questions_and_answers.map((q) => `<li>${esc(q.question)}<br><b>${esc(q.answer)}</b></li>`).join("")}</ul>` : `<p class="k">None. The request was clear.</p>`}
      ${n.plan_review ? `<h3>Search plan review</h3><p>${esc(n.plan_review)}</p>` : ""}
      <h3>Postings</h3><p>Fetched ${n.postings_fetched}, ${n.postings_after_dedupe} after removing duplicates, ${n.postings_analysed} relevant and analysed in ${n.batches} batches.</p>
      <h3>Assumptions</h3>${list(n.assumptions)}
      <h3>Warnings</h3>${list(n.warnings)}
      <h3>Search calls</h3>
      <div class="table-scroll"><table><thead><tr><th>Round</th><th>Title</th><th>Where</th><th>Days</th><th>Page</th><th>Results</th></tr></thead><tbody>
      ${n.search_attempts.map((a) => `<tr><td>${a.round}</td><td>${esc(a.what)}</td><td>${esc(a.where || a.country)}</td><td>${a.max_days_old}</td><td>${a.page}</td><td>${a.error ? `<span class="err">${esc(a.error)}</span>` : a.results}</td></tr>`).join("")}
      </tbody></table></div>
      <p class="fnote">Source: ${esc(n.data_source)}</p></div>`;
  }

  function download(name, text, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([text], { type })); a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }

  // ---------- shortcuts back to the request
  function newRequest() {
    $("#hero").scrollIntoView({ block: "start" });
    setTimeout(() => { $("#request").focus({ preventScroll: true }); $("#request").select(); }, calm ? 0 : 700);
  }
  $("#start").addEventListener("click", newRequest);
  document.querySelectorAll("[data-try]").forEach((b) => b.addEventListener("click", () => {
    $("#request").value = b.dataset.try; $("#request").focus();
  }));

  loadConfig().catch((err) => { $("#mode-note").textContent = "Could not reach the server: " + err.message; });
  loadMemory();
})();
