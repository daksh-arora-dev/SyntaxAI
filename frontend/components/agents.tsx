"use client";

import { useEffect, useRef, type RefObject } from "react";

// The supplied loop carries the chrome reflections and eye movement.
// Project small light trails around it, with the far side hidden behind the agents.
export function Agents({ paused, focus, stage }: {
  paused: boolean;
  focus: number | null;
  stage: RefObject<HTMLElement | null>;
}) {
  const video = useRef<HTMLVideoElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const target = useRef(focus);
  const elapsed = useRef(0);
  useEffect(() => { target.current = focus; }, [focus]);

  useEffect(() => {
    const scene = stage.current!;
    const movie = video.current!;
    const layer = canvas.current!;
    const ctx = layer.getContext("2d");
    if (paused) {
      movie.pause();
      return;
    }

    let frame = 0;
    let last = 0;
    let x = 0, y = 0, aimX = 0, aimY = 0;
    const intensity = [0, 0, 0, 0];
    const heights = [.29, .47, .66, .78];
    let ratio = 1;

    function move(event: PointerEvent) {
      if (event.pointerType === "touch") return;
      const bounds = scene.getBoundingClientRect();
      aimX = (event.clientX - bounds.left) / bounds.width * 2 - 1;
      aimY = (event.clientY - bounds.top) / bounds.height * 2 - 1;
    }

    function reset() { aimX = aimY = 0; }

    // Bound the backing buffer even on very dense phone displays.
    const observer = new ResizeObserver(([entry]) => {
      ratio = Math.min(window.devicePixelRatio, 1.5, 1200 / entry.contentRect.height);
      layer.width = Math.round(entry.contentRect.width * ratio);
      layer.height = Math.round(entry.contentRect.height * ratio);
    });
    observer.observe(layer);

    function draw(now: number) {
      if (!ctx) return;
      const dt = Math.min((now - last) / 1000, .05);
      last = now;
      const t = elapsed.current += dt;
      const ease = 1 - Math.exp(-6 * dt);
      if (Math.abs(aimX - x) + Math.abs(aimY - y) > .001) {
        x += (aimX - x) * ease;
        y += (aimY - y) * ease;
        scene.style.setProperty("--x", x.toFixed(4));
        scene.style.setProperty("--y", y.toFixed(4));
      }
      const w = layer.width, h = layer.height;
      ctx.clearRect(0, 0, w, h);
      for (let lane = 0; lane < 4; lane++) {
        const strength = intensity[lane] += ((target.current === lane ? 1 : 0) - intensity[lane]) * ease;
        const side = lane % 2 ? 1 : -1;
        const height = heights[lane];
        const color = lane === 0 || lane === 3 ? "#ff64dc" : "#a4aaff";
        // Stagger the packets. Each follows a shallow arc between a panel and the stack.
        const phase = (t * .36 + lane * .257) % 1;
        const length = .51 + strength * .4;
        if (phase < length) {
          const progress = phase / length;
          const head = lane % 3 === 0 ? progress : 1 - progress;
          const glow = Math.sin(Math.PI * progress);
          for (let j = 0; j < 14; j++) {
            const u = head + (lane % 3 === 0 ? -1 : 1) * j * .012;
            const px = w * (.5 + side * (.195 + u * .265));
            const py = h * (height + .052 * Math.sin(u * Math.PI) - .03 * u);
            ctx.fillStyle = j === 0 ? "#fff2fc" : color;
            ctx.globalAlpha = glow * (.46 + strength * .48) * (1 - j / 14) ** 2;
            ctx.beginPath();
            ctx.arc(px, py, (j === 0 ? 1.6 : 1) * ratio, 0, Math.PI * 2);
            ctx.fill();
          }
        }
        for (let i = 0; i < 8; i++) {
          const a = t * (.45 + i * .028) + i * 2.4 + lane;
          const depth = Math.sin(a);
          const radius = w * (.29 + .15 * Math.cos(a) + .04 * Math.sin(3 * a + lane));
          const px = w * (.5 + .019 * x * depth) + side * radius;
          const py = h * (height + .075 * Math.sin(a + i) + depth * (.09 + .02 * y));
          const size = Math.min(w, h) * (.001 + .0011 * (1 + depth)) * (1 + strength * .55);
          const alpha = (.18 + .31 * strength) * (1 + depth) * Math.min(1, Math.max(0, radius / w * 12 - 2.4));
          if (alpha < .01) continue;
          ctx.fillStyle = color;
          ctx.globalAlpha = alpha * .18;
          ctx.beginPath();
          ctx.arc(px, py, size * 3, 0, Math.PI * 2);
          ctx.fill();
          ctx.globalAlpha = alpha;
          ctx.beginPath();
          ctx.arc(px, py, size, 0, Math.PI * 2);
          ctx.fill();
        }
      }
      frame = requestAnimationFrame(draw);
    }

    let visible = false;
    function playback() {
      cancelAnimationFrame(frame);
      if (visible && !document.hidden) {
        void movie.play().catch(() => { /* The poster stays visible if playback is blocked. */ });
        frame = requestAnimationFrame(draw);
      } else {
        movie.pause();
      }
    }

    const intersection = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      playback();
    });
    intersection.observe(movie);
    scene.addEventListener("pointermove", move);
    scene.addEventListener("pointerleave", reset);
    document.addEventListener("visibilitychange", playback);
    return () => {
      cancelAnimationFrame(frame);
      movie.pause();
      intersection.disconnect();
      observer.disconnect();
      scene.removeEventListener("pointermove", move);
      scene.removeEventListener("pointerleave", reset);
      document.removeEventListener("visibilitychange", playback);
    };
  }, [paused, stage]);

  return (
    <div className="agents" aria-hidden>
      <video muted loop playsInline preload="none" poster="/agents.jpg" ref={video} src="/agents.mp4" />
      <canvas ref={canvas} />
    </div>
  );
}
