import type { Asset, Job } from "@/lib/marketing";

export type Ratio = "portrait" | "landscape";
export type Layer = "headline" | "detail" | "cta" | "logo" | "photo";
export type Point = { x: number; y: number };
export type Scene = { title: string; seconds: number };
export type Design = {
  kind: "image" | "video" | "reel";
  headline: string;
  detail: string;
  cta: string;
  caption: string;
  ink: string;
  background: string;
  accent: string;
  size: number;
  shade: number;
  align: "left" | "center" | "right";
  logo: string | null;
  photo: string | null;
  positions: Record<string, Point>;
  scenes: Scene[];
};
export type Trace = { type: "chat" | "image"; request: Record<string, unknown>; response?: string };
export type Version = {
  design: Design;
  refs: string[];
  parent: number;
  label: string;
  instruction?: string;
  reply?: string;
  suggestion?: string;
  records: Trace[];
};
export type Post = Job & {
  updated_at: string;
  result: {
    records?: Trace[];
    studio?: { versions: Version[]; current: number };
  };
};
export type Media = Record<string, HTMLImageElement | HTMLVideoElement>;
export const ratios: Ratio[] = ["portrait", "landscape"];
export const dimensions = { portrait: [1080, 1920], landscape: [1920, 1080] };
export const initial = (name: string): Design => ({
  headline: name,
  detail: "",
  cta: "",
  caption: "",
  kind: "image",
  ink: "#fffaf5",
  background: "#150f34",
  accent: "#ff7859",
  size: 100,
  shade: 15,
  align: "left",
  photo: null,
  logo: null,
  positions: {},
  scenes: [],
});
export const duration = (d: Design) => d.scenes.reduce((n, s) => n + s.seconds, 0) || 5;
export function sceneAt(d: Design, t: number) {
  let start = 0;
  for (const [i, s] of d.scenes.entries()) {
    if (t < start + s.seconds || i === d.scenes.length - 1) return { i, start, title: s.title };
    start += s.seconds;
  }
  return { i: -1, start: 0, title: d.headline };
}

export async function decode(asset: Asset, url: string) {
  const movie = asset.mime.startsWith("video");
  const element = movie ? document.createElement("video") : new Image();
  element.crossOrigin = "anonymous";
  if (element instanceof HTMLVideoElement) {
    element.muted = true;
    element.playsInline = true;
    element.preload = "auto";
  }
  await new Promise<void>((resolve, reject) => {
    element.addEventListener(movie ? "loadeddata" : "load", () => resolve(), { once: true });
    element.onerror = () => reject(Error("Cannot display " + asset.label + ". Check its format and access."));
    element.src = url;
  });
  return element;
}

export async function seek(video: HTMLVideoElement, time: number) {
  const t = time % video.duration;
  if (Math.abs(t - video.currentTime) < 0.001 && !video.seeking) return;
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => reject(Error("Could not read the video frame.")), 8000);
    video.addEventListener(
      "seeked",
      () => {
        clearTimeout(timer);
        resolve();
      },
      { once: true },
    );
    video.currentTime = t;
  });
}

export function sheet(ratio: Ratio) {
  const c = document.createElement("canvas");
  [c.width, c.height] = dimensions[ratio];
  return c;
}

type Box = Point & { width: number; height: number };
type Draw = (ctx: CanvasRenderingContext2D) => void;

// Each stage is painted independently for PSD export or directly onto the preview.
export function paint(
  canvas: HTMLCanvasElement,
  d: Design,
  ratio: Ratio,
  media: Media,
  time = 0,
  layers?: { name: string; canvas: HTMLCanvasElement }[],
) {
  const [w, h] = dimensions[ratio];
  const portrait = ratio === "portrait";
  const target = canvas.getContext("2d")!;
  target.setTransform(canvas.width / w, 0, 0, canvas.height / h, 0, 0);
  target.clearRect(0, 0, w, h);
  const boxes: Partial<Record<Layer, Box>> = {};
  function layer(name: string, draw: Draw) {
    const surface = layers ? sheet(ratio) : canvas;
    const c = surface.getContext("2d")!;
    c.save();
    draw(c);
    c.restore();
    if (layers) {
      layers.push({ name, canvas: surface });
      target.drawImage(surface, 0, 0);
    }
  }
  const point = (key: Layer, x: number, y: number) => d.positions[ratio + ":" + key] ?? { x, y };
  const motion = d.kind !== "image";
  const t = motion ? time : 0;
  const scene = sceneAt(d, t);
  const photo = d.photo && media[d.photo];
  layer("Background", (c) => {
    c.fillStyle = d.background;
    c.fillRect(0, 0, w, h);
    if (photo) return;
    const x = w * (portrait ? 0.69 : 0.78),
      y = h * (portrait ? 0.33 : 0.47);
    const glow = c.createRadialGradient(x, y, 0, x, y, 1140);
    glow.addColorStop(0, d.accent);
    glow.addColorStop(0.35, d.accent + "99");
    glow.addColorStop(1, d.background);
    c.fillStyle = glow;
    c.fillRect(0, 0, w, h);
    c.translate(x, y);
    c.rotate(-0.54 + t * 0.042);
    const orb = c.createRadialGradient(-220, -260, 12, 40, 30, 535);
    orb.addColorStop(0, "#fff4cc");
    orb.addColorStop(0.29, d.accent);
    orb.addColorStop(0.77, d.background);
    orb.addColorStop(1, "#030514");
    c.beginPath();
    c.arc(0, 0, 445, 0, Math.PI * 2);
    c.fillStyle = orb;
    c.fill();
    for (let i = 0; i < 135; i++) {
      c.beginPath();
      c.ellipse(0, i * 1.95 - 105, 1040 - i * 2, 180 + i * 0.65, 0, 0, Math.PI);
      c.strokeStyle = i % 16 === 0 ? "#fff6daaa" : d.accent + "88";
      c.lineWidth = i % 16 === 0 ? 2.3 : 1;
      c.stroke();
    }
  });
  if (photo)
    layer("Photo", (c) => {
      const vw = photo instanceof HTMLVideoElement ? photo.videoWidth : photo.naturalWidth;
      const vh = photo instanceof HTMLVideoElement ? photo.videoHeight : photo.naturalHeight;
      const scale = Math.max(w / vw, h / vh) * (1 + (0.09 * t) / duration(d));
      const p = point("photo", 0.5, 0.5);
      c.drawImage(photo, (w - vw * scale) * p.x, (h - vh * scale) * p.y, vw * scale, vh * scale);
    });
  layer("Shade", (c) => {
    c.globalAlpha = d.shade / 100;
    c.fillStyle = "#07091c";
    c.fillRect(0, 0, w, h);
  });
  if (d.logo && media[d.logo])
    layer("Logo", (c) => {
      const img = media[d.logo!];
      const scale = Math.min(220 / img.width, 145 / img.height);
      const width = img.width * scale,
        height = img.height * scale;
      const p = point("logo", 0.07, 0.07);
      const x = Math.min(w - width, p.x * w),
        y = Math.min(h - height, p.y * h);
      c.drawImage(img, x, y, width, height);
      boxes.logo = { x: x / w, y: y / h, width: width / w, height: height / h };
    });
  function text(key: "headline" | "detail" | "cta", value: string, yDefault: number, size: number) {
    if (!value.trim()) return;
    layer(key, (c) => {
      const maxWidth = w * (portrait ? 0.86 : 0.63);
      const button = key === "cta";
      const pad = button ? 32 : 0;
      const factor = d.align === "left" ? 0 : d.align === "right" ? 1 : 0.5;
      const pos = point(key, 0.07 + factor * 0.86, yDefault);
      let lines: string[] = [];
      do {
        c.font = (key === "detail" ? "550" : "900") + " " + size + "px Nunito, Arial, sans-serif";
        c.letterSpacing = key === "headline" ? -size * 0.046 + "px" : "0px";
        lines = [];
        for (const line of value.split("\n")) {
          let row = "";
          for (const word of line.split(/\s+/)) {
            const next = row ? row + " " + word : word;
            if (row && c.measureText(next).width > maxWidth - 2 * pad) {
              lines.push(row);
              row = word;
            } else row = next;
          }
          lines.push(row);
        }
        const available =
          key === "headline"
            ? d.detail
              ? portrait
                ? 0.18
                : 0.3
              : portrait
                ? 0.28
                : 0.46
            : key === "detail"
              ? portrait
                ? 0.087
                : 0.15
              : 0.1;
        if (lines.length * size * (key === "detail" ? 1.2 : 1.03) <= h * available || size <= 17) break;
        size = Math.floor(size * 0.9);
      } while (true);
      const lineHeight = size * (key === "detail" ? 1.2 : 1.03);
      const width = Math.min(maxWidth, Math.max(...lines.map((line) => c.measureText(line).width)) + pad * 2);
      const height = lineHeight * lines.length + pad * 1.5;
      const x = Math.min(w - width, Math.max(0, pos.x * w - factor * width));
      const rise = motion ? Math.max(0, 1 - (t - scene.start) / 0.48) ** 3 * 65 : 0;
      const y = Math.min(h - height, Math.max(0, pos.y * h + rise));
      if (button) {
        c.beginPath();
        c.roundRect(x, y, width, height, height / 2);
        c.fillStyle = d.accent;
        c.fill();
      }
      c.fillStyle = button ? d.background : d.ink;
      c.textBaseline = "middle";
      c.textAlign = d.align;
      lines.forEach((line, i) =>
        c.fillText(
          line,
          x + pad + factor * (width - 2 * pad),
          y + pad * 0.75 + (i + 0.5) * lineHeight,
          width - 2 * pad,
        ),
      );
      boxes[key] = { x: x / w, y: y / h, width: width / w, height: height / h };
    });
  }
  text(
    "headline",
    motion ? scene.title : d.headline,
    portrait ? 0.59 : 0.3,
    Math.round((153 * d.size) / 100),
  );
  text("detail", d.detail, portrait ? 0.79 : 0.63, 46);
  text("cta", d.cta, portrait ? 0.89 : 0.8, 44);
  return boxes;
}
