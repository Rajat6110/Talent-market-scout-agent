// Render the intro film: draw every frame of film.html in headless Chromium, then encode.
//   uvicorn web.server:app --port 8000 &
//   node scripts/film/render.mjs            needs Playwright and ffmpeg
//   node scripts/film/render.mjs --stills 1,3,6    write a few frames to look at
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";
import fs from "node:fs"; import os from "node:os"; import path from "node:path"; import { fileURLToPath } from "node:url";
const { chromium } = createRequire(import.meta.url)("playwright");
const here = path.dirname(fileURLToPath(import.meta.url)), media = path.resolve(here, "../../web/static/media");
const BASE = process.env.BASE || "http://localhost:8000", FPS = 30, SECONDS = 15, WORKERS = Math.max(1, Math.min(4, os.cpus().length));
const arg = process.argv.indexOf("--stills"), stills = arg > 0 ? process.argv[arg + 1].split(",").map(Number) : null;
const dir = process.env.FRAMES || fs.mkdtempSync(path.join(os.tmpdir(), "film-")); fs.mkdirSync(dir, { recursive: true });
const times = stills || Array.from({ length: FPS * SECONDS }, (_, i) => i / FPS);

await Promise.all(Array.from({ length: Math.min(WORKERS, times.length) }, async (_, w) => {            // one browser each: software WebGL runs on a single thread per browser
  const browser = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
  const page = await browser.newPage({ viewport: { width: 1920, height: 1080 } });
  page.on("pageerror", (e) => { throw e; });
  await page.route("**/film.html", (r) => r.fulfill({ path: path.join(here, "film.html"), contentType: "text/html" }));
  await page.goto(`${BASE}/film.html`); await page.evaluate(() => window.ready);
  for (let i = w; i < times.length; i += WORKERS) {
    await page.evaluate((t) => window.seek(t), times[i]);
    await page.screenshot({ path: path.join(dir, `${stills ? "still" : "f"}${String(i).padStart(4, "0")}.jpg`), type: "jpeg", quality: 96 });
  }
  await browser.close();
}));
if (stills) { console.log("stills in", dir); process.exit(0); }
const input = ["-y", "-loglevel", "error", "-framerate", String(FPS), "-i", path.join(dir, "f%04d.jpg")];
const encode = (out, width, rate) => {        // two passes: thousands of moving lights need the bits where the motion is
  const log = path.join(dir, `pass-${width}`), common = [...input, "-vf", `scale=${width}:-2`, "-c:v", "libx264", "-preset", "medium", "-b:v", rate, "-pix_fmt", "yuv420p", "-passlogfile", log];
  execFileSync("ffmpeg", [...common, "-pass", "1", "-an", "-f", "null", "-"]);
  execFileSync("ffmpeg", [...common, "-pass", "2", "-movflags", "+faststart", path.join(media, out)]);
};
encode("intro.mp4", 1920, "4400k");
encode("intro-720.mp4", 1280, "2000k");
// shown when WebGL is unavailable
execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-i", path.join(dir, `f${String(4.2 * FPS).padStart(4, "0")}.jpg`), "-vf", "scale=1600:-2", "-q:v", "5", path.join(media, "poster.jpg")]);
console.log("written to", media);
