/* Drives the live city behind the page: hero, the run in progress, and the scroll-through of how it works.
 * The page tells it what is happening through window.scene.setRun("search" | "ask" | "done" | null). */
(() => {
  const canvas = document.getElementById("city"), root = document.documentElement;
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const small = matchMedia("(max-width: 860px)");
  const city = window.createCity?.(canvas, { count: small.matches ? 16000 : 34000 });
  window.scene = { setRun() {}, powerOn() {} };
  if (!city) { root.classList.add("no-webgl"); return; }

  const clamp = (v) => Math.max(0, Math.min(1, v)), lerp = (a, b, t) => a + (b - a) * t;
  const smooth = (t) => t * t * (3 - 2 * t);

  // one pose per stop: the hero, the run, then the six steps of "How it works"
  const POSES = {
    hero:  { form: "city",  eye: [16, 23, 76],  target: [0, 7.5, 0],  city: 1,   beam: 0,  found: 0, shift: [0.42, 0.1], aperture: 0.35 },
    run:   { form: "city",  eye: [0, 62, 92],   target: [0, 0, 0],    city: 0.75, beam: 0, found: 0, shift: [0.34, 0], aperture: 0 },
    ask:   { form: "split", eye: [0, 30, 100],  target: [0, 22, 0],   city: 0.45, beam: 0, found: 1, shift: [0.38, 0.02], aperture: 0 },
    fetch: { form: "city",  eye: [0, 58, 88],   target: [0, 0, 0],    city: 0.85, beam: 30, found: 0, shift: [0.36, 0], aperture: 0 },
    widen: { form: "city",  eye: [0, 104, 118], target: [0, 0, 0],    city: 0.95, beam: 78, found: 0, shift: [0.36, 0], aperture: 0 },
    pay:   { form: "curve", eye: [0, 27, 104],  target: [0, 21, 0],   city: 0.4, beam: 0,  found: 1, shift: [0.38, 0], aperture: 0 },
    skill: { form: "bars",  eye: [0, 28, 104],  target: [0, 23, 0],   city: 0.4, beam: 0,  found: 1, shift: [0.42, 0], aperture: 0 },
    brief: { form: "page",  eye: [0, 28, 96],   target: [0, 25, 0],   city: 0.45, beam: 0, found: 1, shift: [0.42, 0], aperture: 0 },
  };
  const NUM = ["city", "beam", "found", "aperture"], VEC = ["eye", "target", "shift"];

  const hero = document.getElementById("hero"), work = document.getElementById("work");
  const stops = [...document.querySelectorAll("[data-pose]")];
  const labels = [...document.querySelectorAll("#labels [data-at]")].map((el) => ({ el, at: el.dataset.at.split(",").map(Number), pose: el.dataset.for }));

  let run = null, runMix = 0, sweepFrom = 0, t0 = performance.now(), wokeAt = null, ptr = null, ptrOn = 0, visible = true, raf = 0, view = [0, 0];
  const pointer = { x: 0.5, y: 0.5, inside: false };

  function size() {
    const dpr = Math.min(devicePixelRatio || 1, small.matches ? 1.5 : 1.75);
    view = [canvas.clientWidth, canvas.clientHeight];
    canvas.width = Math.round(view[0] * dpr); canvas.height = Math.round(view[1] * dpr);
  }

  /** Where the page is between two stops: {from, to, t}. */
  function place() {
    const mid = innerHeight * 0.5, seq = [{ name: "hero", y: hero.getBoundingClientRect().bottom - innerHeight * 0.75 },
      ...stops.map((el) => { const r = el.getBoundingClientRect(); return { name: el.dataset.pose, y: r.top + r.height / 2 }; })];
    let i = seq.findIndex((s) => s.y > mid);
    if (i === -1) i = seq.length;
    if (i === 0) return { from: "hero", to: "hero", t: 0 };
    if (i === seq.length) { const last = seq[i - 1].name; return { from: last, to: last, t: 0 }; }
    const u = clamp((mid - seq[i - 1].y) / (seq[i].y - seq[i - 1].y));
    return { from: seq[i - 1].name, to: seq[i].name, t: smooth(clamp((u - 0.22) / 0.56)) };     // hold on each stop
  }

  function frame(now) {
    raf = 0;
    const time = calm ? 12 : (now - t0) / 1000, sc = place(), A = POSES[sc.from], B = POSES[sc.to], s = { time, a: A.form, b: B.form, mix: sc.t };
    for (const k of NUM) s[k] = lerp(A[k], B[k], sc.t);
    for (const k of VEC) s[k] = A[k].map((v, i) => lerp(v, B[k][i], sc.t));
    if (A.form === B.form) { s.a = "city"; s.mix = A.form === "city" ? 0 : 1; }

    // a run in progress takes over the sky while its section is on screen
    const box = work.getBoundingClientRect(), busy = (run === "search" || run === "ask") && box.height > 0 && box.top < innerHeight * 0.6 && box.bottom > innerHeight * 0.4;
    runMix = calm ? Number(busy) : runMix + (Number(busy) - runMix) * 0.05;
    if (runMix > 0.004) {
      const R = POSES.run;
      for (const k of NUM) s[k] = lerp(s[k], R[k], runMix);
      for (const k of VEC) s[k] = s[k].map((v, i) => lerp(v, R[k][i], runMix));
      s.mix *= 1 - runMix;
      s.found = 0;
      s.beam = run === "ask" ? 0 : calm ? 60 : 118 * Math.pow(((now - sweepFrom) / 3400) % 1, 1.2) + 0.01;
    }
    if (small.matches) {                       // narrow screens: subject on top, and far enough back to fit
      const far = (p) => (p.form === "split" || p.form === "bars" ? 2.25 : p.form === "curve" ? 1.9 : 1.5) * Math.max(0.75, Math.min(1, 0.46 / (view[0] / view[1])));
      const k = lerp(lerp(far(A), far(B), sc.t), 1.5, runMix), left = (p) => (p.form === "bars" ? 0.2 : 0);
      s.exposure = 1.7;
      s.shift = [lerp(left(A), left(B), sc.t), 0.3];
      s.eye = s.eye.map((v, i) => s.target[i] + (v - s.target[i]) * k);
    }

    if (!calm) {                               // slow drift, and a nudge towards the pointer
      const drift = s.mix === 0 && A.form === "city" ? 1 : 0.25, yaw = (Math.sin(time * 0.06) * 0.22 + (pointer.x - 0.5) * 0.08) * drift;
      const [x, y, z] = s.eye, c = Math.cos(yaw), n = Math.sin(yaw);
      s.eye = [x * c + z * n, y + (0.5 - pointer.y) * 2 * drift, z * c - x * n];
      s.on = wokeAt == null ? 0 : Math.pow(clamp((now - wokeAt) / 2600), 1.5);
    }
    const over = pointer.inside ? city.ground(pointer.x, pointer.y) : null;
    ptrOn += ((over ? 1 : 0) - ptrOn) * 0.08;
    if (over) ptr = ptr ? ptr.map((v, i) => lerp(v, over[i], 0.14)) : over;
    if (ptr && ptrOn > 0.01) { s.pointer = ptr; s.pointerOn = ptrOn; }
    city.render(s);

    for (const l of labels) {
      const w = (sc.from === l.pose ? 1 - sc.t : sc.to === l.pose ? sc.t : 0) * (1 - runMix), q = w > 0.6 ? city.project(l.at) : null;
      l.el.style.opacity = q ? (w - 0.6) / 0.4 : 0;
      if (q) l.el.style.transform = `translate(${q[0] * view[0]}px, ${q[1] * view[1]}px)`;
    }
    if (!calm) loop();
  }
  const loop = () => { if (visible && !document.hidden && !raf) raf = requestAnimationFrame(frame); };

  // the brief sits on plain black, so stop drawing while it fills the screen
  const covered = document.getElementById("brief");
  const check = () => {
    const r = covered.getBoundingClientRect();
    visible = covered.hidden || r.top > 0 || r.bottom < innerHeight;
    loop();
  };
  addEventListener("scroll", check, { passive: true });
  addEventListener("resize", () => { size(); loop(); });
  document.addEventListener("visibilitychange", loop);
  addEventListener("pointermove", (e) => {
    if (e.pointerType === "touch") return;
    pointer.x = e.clientX / innerWidth; pointer.y = e.clientY / innerHeight; pointer.inside = !e.target.closest?.(".console, .sheet, .brief-wrap");
  }, { passive: true });
  document.addEventListener("pointerleave", () => { pointer.inside = false; });
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); visible = false; root.classList.add("no-webgl"); });

  window.scene = {
    setRun(state) { if (state === "search") sweepFrom = performance.now(); run = state; check(); },
    powerOn() { wokeAt = performance.now(); loop(); },
  };
  size(); check();
})();
