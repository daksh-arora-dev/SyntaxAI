"use client";

import { useEffect, useRef, useState } from "react";
import { dimensions, paint, type Design, type Layer, type Media, type Ratio } from "./design";

type Props = {
  design: Design;
  ratio: Ratio;
  media: Media;
  time: number;
  width: number;
  label: string;
  select?: (key: Layer) => void;
  change?: (d: Partial<Design>) => void;
};

export function Canvas({ design, ratio, media, time, width, label, select, change }: Props) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [w, h] = dimensions[ratio];
  const boxes = useRef<ReturnType<typeof paint>>({});
  const [hover, setHover] = useState<Layer>();
  const drag = useRef<{ key: Layer; x: number; y: number; left: number; top: number } | null>(null);
  const [fonts, setFonts] = useState(false);
  useEffect(() => {
    document.fonts.load("900 90px Nunito").then(() => setFonts(true));
  }, []);
  useEffect(() => {
    const frame = () => {
      if (ref.current) boxes.current = paint(ref.current, design, ratio, media, time);
    };
    frame();
    const video = design.photo && media[design.photo];
    if (video instanceof HTMLVideoElement) {
      video.addEventListener("seeked", frame);
      return () => video.removeEventListener("seeked", frame);
    }
  }, [design, ratio, media, time, fonts, width]);
  function hit(e: React.PointerEvent) {
    const r = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width,
      y = (e.clientY - r.top) / r.height;
    const key =
      (Object.keys(boxes.current) as Layer[]).reverse().find((k) => {
        const b = boxes.current[k]!;
        return x >= b.x && x <= b.x + b.width && y >= b.y && y <= b.y + b.height;
      }) ?? "photo";
    return { key, x, y };
  }
  const border = hover && boxes.current[hover];
  return (
    <figure style={{ width }}>
      <div className="art">
        <canvas
          ref={ref}
          width={Math.min(w, Math.round(width * 2))}
          height={Math.min(h, Math.round((width * 2 * h) / w))}
          aria-label={label + " preview"}
          style={{ cursor: change ? (hover === "photo" ? "pointer" : "move") : "default" }}
          onPointerDown={(e) => {
            if (!change) return;
            const { key, x, y } = hit(e);
            const b = boxes.current[key];
            const align = design.align === "left" || key === "logo" ? 0 : design.align === "right" ? 1 : 0.5;
            const p = design.positions[ratio + ":" + key];
            drag.current = {
              key,
              x,
              y,
              left: p?.x ?? (b ? b.x + b.width * align : 0.5),
              top: p?.y ?? b?.y ?? 0.5,
            };
            e.currentTarget.setPointerCapture(e.pointerId);
            select?.(key);
          }}
          onPointerLeave={() => setHover(undefined)}
          onPointerUp={() => {
            drag.current = null;
          }}
          onPointerCancel={() => {
            drag.current = null;
          }}
          onPointerMove={(e) => {
            if (!change) return;
            const { key, x, y } = hit(e),
              start = drag.current;
            setHover(start?.key ?? key);
            if (!start || (!design.photo && start.key === "photo")) return;
            const clamp = (n: number) => Math.max(0, Math.min(n, 1));
            const sign = start.key === "photo" ? -1 : 1;
            change({
              positions: {
                ...design.positions,
                [ratio + ":" + start.key]: {
                  x: clamp(start.left + sign * (x - start.x)),
                  y: clamp(start.top + sign * (y - start.y)),
                },
              },
            });
          }}
        />
        {border && (
          <i
            style={{
              left: border.x * 100 + "%",
              top: border.y * 100 + "%",
              width: border.width * 100 + "%",
              height: border.height * 100 + "%",
            }}
          />
        )}
      </div>
      <figcaption>
        {label} <span>{ratio === "portrait" ? "9:16" : "16:9"}</span>
      </figcaption>
    </figure>
  );
}
