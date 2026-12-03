// Same-origin Streamlit iframe. The parent owns the effect across iframe reruns.
((requestedIntensity) => {
  try {
    const page = window.parent;
    const document = page.document;
    const reduced = page.matchMedia("(prefers-reduced-motion: reduce)");
    const coarse = page.matchMedia("(pointer: coarse)");
    const touch = page.navigator.maxTouchPoints > 0;
    const key = "__rukoGhostTrail";
    const id = "ruko-ghost-trail";
    const existing = page[key];
    if (existing && document.getElementById(id)) {
      existing.setIntensity(requestedIntensity);
      return;
    }
    if (!requestedIntensity || touch || coarse.matches || reduced.matches) return;

    const canvas = document.createElement("canvas");
    const context = canvas.getContext("2d", { alpha: true });
    if (!context || document.getElementById(id)) return;
    canvas.id = id;
    canvas.setAttribute("aria-hidden", "true");
    Object.assign(canvas.style, {
      position: "fixed", inset: "0", width: "100%", height: "100%",
      pointerEvents: "none", mixBlendMode: "screen", zIndex: "2147483000",
    });

    const points = [];
    let intensity = 0;
    let frame = 0;
    let width = 0;
    let height = 0;
    const fadeMs = 1000;
    const maxPoints = 20;

    function stop() {
      if (frame) page.cancelAnimationFrame(frame);
      frame = 0;
      points.length = 0;
      context.clearRect(0, 0, width, height);
    }

    function resize() {
      width = page.innerWidth;
      height = page.innerHeight;
      const ratio = Math.min(page.devicePixelRatio || 1, 1);
      canvas.width = Math.ceil(width * ratio);
      canvas.height = Math.ceil(height * ratio);
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
    }

    function setIntensity(value) {
      intensity = Math.max(0, Math.min(1, value));
      if (!intensity || reduced.matches || coarse.matches) stop();
    }

    function paint(time) {
      frame = 0;
      context.clearRect(0, 0, width, height);
      while (points.length && time - points[0].time >= fadeMs) points.shift();
      const count = points.length;
      if (!count || !intensity || reduced.matches || coarse.matches) return;
      for (let index = 0; index < count; index++) {
        const point = points[index];
        const age = Math.max(0, time - point.time) / fadeMs;
        const weight = (index + 1) / count * (1 - age);
        const radius = 8 + 42 * weight;
        const glow = context.createRadialGradient(point.x, point.y, 0, point.x, point.y, radius);
        glow.addColorStop(0, "#FFD166");
        glow.addColorStop(1, "#FFD16600");
        context.fillStyle = glow;
        context.globalAlpha = 0.16 * intensity * weight;
        context.fillRect(point.x - radius, point.y - radius, radius * 2, radius * 2);
      }
      context.globalAlpha = 1;
      frame = page.requestAnimationFrame(safePaint);
    }

    function safePaint(time) {
      try { paint(time); } catch (_) { stop(); }
    }

    function track(event) {
      try {
        if (!intensity || touch || coarse.matches || reduced.matches || event.pointerType === "touch") return;
        points.push({ x: event.clientX, y: event.clientY, time: page.performance.now() });
        if (points.length > maxPoints) points.shift();
        if (!frame) frame = page.requestAnimationFrame(safePaint);
      } catch (_) { stop(); }
    }

    resize();
    document.body.appendChild(canvas);
    page[key] = { setIntensity };
    page.addEventListener("pointermove", track, { passive: true });
    page.addEventListener("resize", resize, { passive: true });
    page.addEventListener("blur", stop);
    reduced.addEventListener("change", stop);
    coarse.addEventListener("change", stop);
    setIntensity(requestedIntensity);
  } catch (_) {
    // The lesson still works when the iframe cannot access the parent document.
  }
})(__RUKO_TRAIL_INTENSITY__);
