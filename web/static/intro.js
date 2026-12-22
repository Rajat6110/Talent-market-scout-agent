/* The intro film: plays once per browser tab, can always be skipped, and never blocks the page. */
(() => {
  const box = document.getElementById("intro"), video = document.getElementById("intro-video"), bar = document.getElementById("intro-bar");
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let returnTo = null, stall = 0;

  function open(auto) {
    returnTo = auto ? null : document.activeElement;
    video.src ||= innerWidth * (devicePixelRatio || 1) > 1400 ? video.dataset.large : video.dataset.small;
    video.currentTime = 0;
    box.hidden = false; box.classList.remove("leaving");
    document.body.classList.add("film-open");
    document.getElementById("intro-skip").focus({ preventScroll: true });
    clearTimeout(stall);
    if (auto) stall = setTimeout(() => { if (video.currentTime === 0) close(); }, 3500);   // slow connection: go straight to the page
    video.play().catch(close);                                                             // autoplay refused
  }
  function close() {
    if (box.hidden || box.classList.contains("leaving")) return;
    clearTimeout(stall);
    try { sessionStorage.setItem("scout-intro", "seen"); } catch { /* private mode */ }
    box.classList.add("leaving"); document.body.classList.remove("film-open");
    start();
    setTimeout(() => { video.pause(); box.hidden = true; returnTo?.focus({ preventScroll: true }); }, calm ? 0 : 900);
  }
  function start() { document.body.classList.add("ready"); window.scene?.powerOn(); }

  video.addEventListener("ended", close);
  video.addEventListener("error", close);
  video.addEventListener("timeupdate", () => { bar.style.transform = `scaleX(${video.currentTime / (video.duration || 1)})`; });
  document.getElementById("intro-skip").addEventListener("click", close);
  document.getElementById("watch-intro").addEventListener("click", () => open(false));
  addEventListener("keydown", (e) => {
    if (box.hidden) return;
    if (e.key === "Escape") close();
    if (e.key === "Tab") { e.preventDefault(); document.getElementById("intro-skip").focus(); }
  });

  let seen = false;
  try { seen = sessionStorage.getItem("scout-intro") === "seen"; } catch { /* private mode */ }
  if (calm || seen || navigator.connection?.saveData || location.hash) start(); else open(true);
})();
