/* The night city: every light is a job posting.
 *
 * One WebGL point cloud with several "formations" (city, clusters, pay curve, skill bars, page, title).
 * A frame is described entirely by a plain state object, so the same engine drives the live page
 * (web/static/scene.js) and the intro film, which is rendered frame by frame (scripts/film/).
 *
 *   const city = createCity(canvas, { count: 30000 });
 *   city.render({ a: "city", b: "curve", mix: 0.4, eye: [0, 26, 88], target: [0, 6, 0], time: 1.2 });
 */
(function (root) {
  const AMBER = [1.0, 0.5, 0.14], LAMP = [1.0, 0.68, 0.32], WINDOW = [0.62, 0.76, 1.0], WARM = [1.0, 0.72, 0.42];
  const COBALT = [0.33, 0.45, 1.0], ICE = [0.74, 0.82, 1.0];

  function rng(seed) {                       // mulberry32: same city every time
    let a = seed >>> 0;
    return () => {
      a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  // ------------------------------------------------------------------ the city itself
  const riverX = (z) => 30 + 13 * Math.sin(z / 26) + 5 * Math.sin(z / 9);
  const inRiver = (x, z) => Math.abs(x - riverX(z)) < 4.2;
  const hash2 = (x, z) => { const s = Math.sin(x * 127.1 + z * 311.7) * 43758.5453; return s - Math.floor(s); };
  const rot = (x, z, a) => [x * Math.cos(a) - z * Math.sin(a), x * Math.sin(a) + z * Math.cos(a)];

  function buildCity(n, rand) {
    const P = [];                            // {x,y,z,size,c,alpha,dx,dz,speed}
    const BLOCK = 4.6, TILT = -0.3;
    const add = (x, y, z, size, c, alpha, dx = 0, dz = 0, speed = 0) => P.push({ x, y, z, size, c, alpha, dx, dz, speed });

    const nWin = Math.floor(n * 0.4), nTraffic = Math.floor(n * 0.06), nStreet = n - nWin - nTraffic;

    // buildings: windows on the faces of blocks, tallest downtown
    let guard = 0;
    while (P.length < nWin && guard++ < n * 40) {
      const r0 = 34 * Math.pow(rand(), 0.8), a0 = rand() * 6.2832;
      const gx = Math.round((r0 * Math.cos(a0)) / BLOCK), gz = Math.round((r0 * Math.sin(a0)) / BLOCK);
      const lot = Math.floor(rand() * 4), h1 = hash2(gx + lot * 7.7, gz - lot * 3.1), h2 = hash2(gx - lot, gz + 11.3 * lot);
      const cx = gx * BLOCK + (lot % 2 ? 0.98 : -0.98), cz = gz * BLOCK + (lot > 1 ? 0.98 : -0.98);
      const r = Math.hypot(cx, cz);
      const tall = 21 * Math.exp(-Math.pow(r / 10.5, 2)) * (0.3 + 0.95 * h1) + 4.5 * Math.exp(-r / 20) * h2 + 0.5;
      const floors = Math.max(1, Math.round(tall / 0.55));
      if (rand() > 0.12 + floors / 26) continue;
      const half = 0.55 + 0.25 * h2, face = Math.floor(rand() * 4), u = (Math.floor(rand() * 7) / 6 - 0.5) * 2 * half;
      const lx = face === 0 ? half : face === 1 ? -half : u, lz = face === 2 ? half : face === 3 ? -half : u;
      const [x, z] = rot(cx + lx, cz + lz, TILT);
      if (inRiver(x, z)) continue;
      const fl = Math.floor(rand() * floors), y = 0.3 + fl * 0.55;
      const lit = hash2(gx * 3 + fl, gz * 5 + face + lot);
      if (lit < 0.22) continue;              // dark floors, so towers read as towers
      add(x, y, z, 0.15 + 0.07 * rand(), h2 > 0.55 ? WINDOW : WARM, 0.2 + 0.34 * rand());
    }

    // streets: a downtown grid, then districts with their own angle
    guard = 0;
    const streetTarget = nWin + nStreet;
    while (P.length < streetTarget && guard++ < n * 60) {
      const r0 = 132 * Math.pow(rand(), 0.72), a0 = rand() * 6.2832;
      let x = r0 * Math.cos(a0), z = r0 * Math.sin(a0);
      const core = r0 < 36, d = core ? 0 : 1 + Math.floor(((Math.atan2(z, x) + 3.1416) / 6.2832) * 7);
      const ang = core ? TILT : TILT + (hash2(d, 3) - 0.5) * 1.3, gap = core ? BLOCK : 5.6 + 2.6 * hash2(d, 9);
      let [u, v] = rot(x, z, -ang);
      let line;
      if (rand() < 0.5) { line = Math.round(u / gap); u = line * gap + (core ? gap / 2 : 0); v = Math.round(v / 0.62) * 0.62; }
      else { line = Math.round(v / gap); v = line * gap + (core ? gap / 2 : 0); u = Math.round(u / 0.62) * 0.62; }
      [x, z] = rot(u, v, ang);
      const major = ((line % 4) + 4) % 4 === 0, r = Math.hypot(x, z);
      const patch = hash2(Math.floor(x / 15), Math.floor(z / 15));
      if (!major && !core && rand() > 0.25 + 0.9 * patch - r / 260) continue;
      if (inRiver(x, z) && !(major && Math.abs(line) % 8 === 0)) continue;
      add(x + (rand() - 0.5) * 0.12, 0.1, z + (rand() - 0.5) * 0.12, major ? 0.27 : 0.18, major ? LAMP : AMBER, (major ? 0.95 : 0.6) * (0.55 + 0.45 * rand()));
    }

    // traffic on three radial highways and a ring road
    while (P.length < n) {
      const k = Math.floor(rand() * 4), out = rand() < 0.5, t = rand();
      const c = out ? [1.0, 0.24, 0.16] : [1.0, 0.94, 0.82];
      if (k < 3) {
        const a = TILT + 0.5 + k * 2.15, r = 12 + 112 * t, bend = Math.sin(r / 22 + k) * 3.4, off = out ? 0.38 : -0.38;
        const ax = Math.cos(a), az = Math.sin(a), sgn = out ? 1 : -1;
        add(ax * r - az * (bend + off), 0.18, az * r + ax * (bend + off), 0.23, c, 0.9, ax * 9 * sgn, az * 9 * sgn, 0.1 + 0.05 * rand());
      } else {
        const a = t * 6.2832, r = 45 + (out ? 0.45 : -0.45), s = out ? 1 : -1;
        add(Math.cos(a) * r, 0.18, Math.sin(a) * r, 0.22, c, 0.85, -Math.sin(a) * 4 * s, Math.cos(a) * 4 * s, 0.16);
      }
    }
    return P;
  }

  // ------------------------------------------------------------------ what the matching lights become
  const FORMS = {
    split(j, m, rand) {                      // three possible meanings of one vague request
      const k = j % 3, cx = [-21, 0, 21][k], R = 7.4;
      const u = 2 * rand() - 1, a = rand() * 6.2832, r = R * Math.cbrt(rand() * 0.75 + 0.25), s = Math.sqrt(1 - u * u);
      return { p: [cx + r * s * Math.cos(a), 25 + r * u, r * s * Math.sin(a)], size: 0.2, c: [LAMP, ICE, COBALT][k], alpha: 0.75 };
    },
    curve(j, m, rand) {                      // the spread of pay: a skewed hill, middle half brightest
      const g = Math.sqrt(-2 * Math.log(1 - rand())) * Math.cos(6.2832 * rand());
      const v = Math.exp(0.36 * g), dens = (t) => Math.exp(-Math.pow(Math.log(t) / 0.36, 2) / 2) / t;
      const x = (v - 1.12) * 33, top = 27 * dens(v), y = rand() < 0.16 ? top : top * Math.sqrt(rand());
      const mid = v > Math.exp(-0.6745 * 0.36) && v < Math.exp(0.6745 * 0.36);
      return { p: [x, 8 + y, (rand() - 0.5) * 5], size: mid ? 0.22 : 0.17, c: mid ? ICE : COBALT, alpha: (mid ? 0.95 : 0.6) * (0.45 + 0.55 * (y / (top + 0.01))) };
    },
    bars(j, m, rand) {                       // skills, most requested first
      const L = [56, 44, 34, 27, 19], total = 180;
      let t = (j / m) * total, k = 0;
      while (k < 4 && t > L[k]) { t -= L[k]; k++; }
      const x = -30 + Math.round((rand() * L[k]) / 1.15) * 1.15;
      return { p: [x, 39 - k * 7.2 + (rand() - 0.5) * 3.9, (rand() - 0.5) * 1.4], size: 0.17, c: k === 0 ? ICE : COBALT, alpha: 0.85 };
    },
    page(j, m, rand) {                       // the finished brief
      const W = 34, H = 42, cx = 0, cy = 27, k = rand();
      let x, y, c = COBALT, alpha = 0.75, size = 0.17;
      if (k < 0.24) {
        const per = rand() * 2 * (W + H);
        if (per < W) { x = per - W / 2; y = H / 2; } else if (per < 2 * W) { x = per - 1.5 * W; y = -H / 2; }
        else if (per < 2 * W + H) { x = -W / 2; y = per - 2 * W - H / 2; } else { x = W / 2; y = per - 2 * W - 1.5 * H; }
      } else if (k < 0.5) { x = -13 + 19 * rand(); y = 13.4 + 3 * rand(); c = LAMP; alpha = 0.9; }
      else if (k < 0.62) { x = -13 + 26 * rand(); y = 9 + 0.7 * rand(); c = ICE; }
      else {
        const row = Math.floor(rand() * 7), len = [24, 26, 20, 25, 26, 22, 13][row];
        x = -13 + Math.round(rand() * len / 0.5) * 0.5; y = 4.2 - row * 3.1 + 0.8 * rand(); c = row % 3 ? COBALT : ICE;
      }
      return { p: [cx + x, cy + y, (rand() - 0.5) * 0.8], size, c, alpha };
    },
  };

  function titlePoints(text, m, rand) {      // sample a line of type into lights
    const cv = document.createElement("canvas"); cv.width = 2400; cv.height = 300;
    const g = cv.getContext("2d", { willReadFrequently: true });
    g.font = "800 190px Archivo"; g.fontStretch = "expanded"; g.letterSpacing = "-3px"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillStyle = "#fff";
    const w = g.measureText(text).width, k = Math.min(1, 2300 / w);
    g.setTransform(k, 0, 0, k, 1200, 150); g.fillText(text, 0, 0);
    const d = g.getImageData(0, 0, 2400, 300).data, on = [];
    for (let y = 0; y < 300; y += 2) for (let x = 0; x < 2400; x += 2) if (d[(y * 2400 + x) * 4 + 3] > 128) on.push([x, y]);
    return Array.from({ length: m }, () => {
      const [x, y] = on[Math.floor(rand() * on.length)];
      const X = (x + rand() * 2 - 1200) / 25;
      return { p: [X, 26 - (y + rand() * 2 - 150) / 25, (rand() - 0.5) * 0.5], size: 0.15, c: rand() < 0.2 ? LAMP : rand() < 0.5 ? ICE : [0.93, 0.95, 1], alpha: 0.95 };
    });
  }

  // ------------------------------------------------------------------ shaders
  const VERT = `
    attribute vec4 aPosA, aPosB, aColA, aColB, aMeta;   // meta: random, random, matched, speed
    attribute vec2 aDir;
    uniform mat4 uVP;
    uniform float uMix, uTime, uPx, uOn, uCity, uFocus, uAperture, uBeam, uFound, uPtrOn, uMatchDim, uGround;   // uGround: 1 while the lights start from the city
    uniform vec2 uShift; uniform vec3 uPtr;
    varying vec4 vCol;
    void main() {
      float m = aMeta.z > .5 ? smoothstep(aMeta.x * .45, aMeta.x * .45 + .55, uMix) : 0.;
      vec3 a = aPosA.xyz, b = aPosB.xyz;
      if (aMeta.w > 0.) a.xz += aDir * (fract(uTime * aMeta.w + aMeta.x) - .5) * 2.;
      vec3 p = mix(a, b, m);
      float arc = sin(3.14159 * m);
      p += arc * vec3(sin(aMeta.y * 40. + p.y * .2) * 3., 2. + aMeta.y * 5., cos(aMeta.x * 40.) * 3.);
      vec4 col = mix(aColA, aColB, m);
      float size = mix(aPosA.w, aPosB.w, m);

      float r = length(aPosA.xz), seen = step(aPosA.y, 60.);
      float front = exp(-pow((r - uBeam) / 3.4, 2.)) * step(.001, uBeam) * mix(1., uGround, aMeta.z);
      float found = uGround * aMeta.z * max(uFound, smoothstep(uBeam, uBeam - 5., r) * step(.001, uBeam)) * (1. - m);
      float near = aMeta.w > 0. ? 0. : exp(-dot(a.xz - uPtr.xz, a.xz - uPtr.xz) / 60.) * uPtrOn * (1. - m) * mix(1., uGround, aMeta.z);
      found = max(found, near * aMeta.z);
      col.rgb = mix(mix(col.rgb, vec3(.24, .38, 1.), found), vec3(.72, .82, 1.), front * .8);
      col.a *= 1. + found * .7 + front * 2.2 + near * .8;
      size *= 1. + found * .35 + front * .6;
      p.y += near * aMeta.z * 1.6 + front * .9;

      float cityOnly = aMeta.z > .5 ? mix(uCity, 1., max(max(m, 1. - uGround), found * .8)) * uMatchDim : uCity;
      col.a *= cityOnly;
      float at = r / 132. * .55 + aMeta.y * .45, lit = uOn * 1.08 - at;    // lights come on one by one, centre first
      col.a *= smoothstep(0., .03, lit) * (1. + 2.2 * (1. - smoothstep(0., .1, lit)) * step(uOn, .999));
      col.a *= .86 + .14 * sin(uTime * (1. + 3. * aMeta.y) + aMeta.x * 60.);

      gl_Position = uVP * vec4(p, 1.);
      float depth = max(gl_Position.w, .1);
      gl_Position.xy += uShift * gl_Position.w;
      float s = size * uPx / depth;
      float coc = abs(depth - uFocus) / depth * uAperture * uPx * .01;
      float full = s * 3. + coc;
      col.a *= min(1., pow(s * 3. / full, 1.35));
      col.a *= exp(-max(depth - 70., 0.) / 105.);
      if (full < 2.4) { col.a *= full / 2.4; full = 2.4; }
      gl_PointSize = min(full, 220.);
      vCol = vec4(col.rgb, col.a);
      vCol.a *= smoothstep(.4, 2., depth);
    }`;
  const FRAG = `
    precision mediump float; varying vec4 vCol; uniform float uExposure;
    void main() {
      float d = length(gl_PointCoord - .5) * 2.;
      float core = smoothstep(.42, .18, d), halo = pow(max(0., 1. - d), 2.6) * .55;
      vec3 c = mix(vCol.rgb, vec3(1.), core * .1);
      gl_FragColor = vec4(c * (core + halo) * vCol.a * uExposure, 1.);
    }`;

  // ------------------------------------------------------------------ small matrix helpers
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const norm = (a) => { const l = Math.hypot(...a) || 1; return a.map((v) => v / l); };
  function viewProj(eye, target, fov, aspect) {
    const f = norm(sub(target, eye)), s = norm(cross(f, [0, 1, 0])), u = cross(s, f);
    const k = 1 / Math.tan(fov / 2), n = 0.1, fr = 600;
    const V = [s[0], u[0], -f[0], 0, s[1], u[1], -f[1], 0, s[2], u[2], -f[2], 0, -dot(s, eye), -dot(u, eye), dot(f, eye), 1];
    const P = [k / aspect, 0, 0, 0, 0, k, 0, 0, 0, 0, (fr + n) / (n - fr), -1, 0, 0, (2 * fr * n) / (n - fr), 0];
    const M = new Float32Array(16);
    for (let c = 0; c < 4; c++) for (let r = 0; r < 4; r++) for (let i = 0; i < 4; i++) M[c * 4 + r] += P[i * 4 + r] * V[c * 4 + i];
    return { M, f, s, u, k };
  }

  function createCity(canvas, opts = {}) {
    const n = opts.count || 30000, rand = rng(opts.seed || 11);
    const gl = canvas.getContext("webgl", { alpha: false, antialias: false, powerPreference: "high-performance", preserveDrawingBuffer: !!opts.preserve });
    if (!gl) return null;

    const pts = buildCity(n, rand);
    const matched = pts.map((p) => p.speed === 0 && rand() < (Math.hypot(p.x, p.z) < 70 ? 0.5 : 0.22));
    const mIdx = []; matched.forEach((v, i) => v && mIdx.push(i));

    const buffer = (data) => { const b = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, b); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW); return b; };
    const basePos = new Float32Array(n * 4), baseCol = new Float32Array(n * 4), meta = new Float32Array(n * 4), dir = new Float32Array(n * 2);
    pts.forEach((p, i) => {
      basePos.set([p.x, p.y, p.z, p.size], i * 4); baseCol.set([...p.c, p.alpha], i * 4);
      meta.set([rand(), rand(), matched[i] ? 1 : 0, p.speed], i * 4); dir.set([p.dx, p.dz], i * 2);
    });
    const forms = { city: { pos: buffer(basePos), col: buffer(baseCol) } };
    const addForm = (name, items) => {
      const pos = basePos.slice(), col = baseCol.slice();
      mIdx.forEach((i, j) => { const it = items[j]; pos.set([...it.p, it.size], i * 4); col.set([...it.c, it.alpha], i * 4); });
      forms[name] = { pos: buffer(pos), col: buffer(col) };
    };
    for (const [name, fn] of Object.entries(FORMS)) addForm(name, mIdx.map((_, j) => fn(j, mIdx.length, rand)));
    if (opts.title) addForm("title", titlePoints(opts.title, mIdx.length, rand));
    const metaBuf = buffer(meta), dirBuf = buffer(dir);

    const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s)); return s; };
    const prog = gl.createProgram();
    gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
    gl.linkProgram(prog); gl.useProgram(prog);
    const at = {}, un = {};
    ["aPosA", "aPosB", "aColA", "aColB", "aMeta", "aDir"].forEach((k) => { at[k] = gl.getAttribLocation(prog, k); gl.enableVertexAttribArray(at[k]); });
    const U = (k) => (un[k] ??= gl.getUniformLocation(prog, k));
    const bind = (name, buf, size) => { gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.vertexAttribPointer(at[name], size, gl.FLOAT, false, 0, 0); };
    bind("aMeta", metaBuf, 4); bind("aDir", dirBuf, 2);
    gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE); gl.disable(gl.DEPTH_TEST); gl.clearColor(0, 0, 0, 1);

    let cam = null, shift = [0, 0];
    function render(s) {
      const w = canvas.width, h = canvas.height, fov = s.fov ?? 0.72;
      cam = { ...viewProj(s.eye, s.target, fov, w / h), eye: s.eye, aspect: w / h };
      shift = s.shift || [0, 0];
      gl.viewport(0, 0, w, h); gl.clear(gl.COLOR_BUFFER_BIT);
      const A = forms[s.a || "city"], B = forms[s.b || s.a || "city"];
      bind("aPosA", A.pos, 4); bind("aColA", A.col, 4); bind("aPosB", B.pos, 4); bind("aColB", B.col, 4);
      gl.uniformMatrix4fv(U("uVP"), false, cam.M);
      const f = (k, v) => gl.uniform1f(U(k), v);
      f("uMix", s.mix ?? 0); f("uTime", s.time ?? 0); f("uPx", (h * cam.k) / 2); f("uOn", s.on ?? 1); f("uCity", s.city ?? 1);
      f("uFocus", s.focus ?? Math.hypot(...sub(s.eye, s.target))); f("uAperture", s.aperture ?? 0); f("uBeam", s.beam ?? 0);
      f("uFound", s.found ?? 0); f("uPtrOn", s.pointer ? s.pointerOn ?? 1 : 0); f("uExposure", s.exposure ?? 1); f("uMatchDim", s.matchDim ?? 1); f("uGround", (s.a || "city") === "city" ? 1 : 0);
      gl.uniform2fv(U("uShift"), shift); gl.uniform3fv(U("uPtr"), s.pointer || [0, 0, 0]);
      gl.drawArrays(gl.POINTS, 0, n);
    }
    /** Where a world point lands, as fractions of the canvas (0..1). */
    function project(p) {
      if (!cam) return null;
      const M = cam.M, w = M[3] * p[0] + M[7] * p[1] + M[11] * p[2] + M[15];
      if (w <= 0) return null;
      const x = (M[0] * p[0] + M[4] * p[1] + M[8] * p[2] + M[12]) / w + shift[0], y = (M[1] * p[0] + M[5] * p[1] + M[9] * p[2] + M[13]) / w + shift[1];
      return [(x + 1) / 2, (1 - y) / 2];
    }
    /** The ground point under a screen position (fractions of the canvas). */
    function ground(fx, fy) {
      if (!cam) return null;
      const x = ((fx * 2 - 1 - shift[0]) * cam.aspect) / cam.k, y = (1 - fy * 2 - shift[1]) / cam.k;
      const d = [0, 1, 2].map((i) => cam.f[i] + cam.s[i] * x + cam.u[i] * y);
      if (d[1] > -0.02) return null;
      const t = -cam.eye[1] / d[1];
      return [cam.eye[0] + d[0] * t, 0, cam.eye[2] + d[2] * t];
    }
    return { render, project, ground, matched: mIdx.length, count: n };
  }

  root.createCity = createCity;
})(typeof window !== "undefined" ? window : globalThis);
