import { useState, useEffect, useRef, type PointerEvent } from "react";
import {
  type Design,
  type Ratio,
  type Layer,
  paint,
  dimensions,
  ratios,
  sceneAt,
  sourceFrame,
} from "./design";
import { type Editor, names, activeDesign, unavailable } from "./editor";
import {
  ArrowUp,
  FileUp,
  FolderOpen,
  Type,
  ImagePlus,
  ChevronLeft,
  ChevronRight,
  Copy,
  Trash2,
  Plus,
  ArrowLeft,
  ArrowRight,
  X,
  MessageSquare,
} from "lucide-react";

export function Mini({
  e,
  d,
  r = e.item.ratio,
  time = 0,
}: {
  e: Editor;
  d: Design;
  r?: Ratio;
  time?: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [w, h] = dimensions[r];
  useEffect(() => {
    if (ref.current) paint(ref.current, d, r, e.s.media, time);
  }, [d, r, e.s.media, time]);
  return (
    <canvas ref={ref} width={320} height={Math.round((320 * h) / w)} style={{ aspectRatio: w + "/" + h }} />
  );
}
const clamp = (n: number) => Math.min(1, Math.max(0, n));
export function Canvas({
  e,
  d,
  r,
  width,
  label,
  readOnly = false,
  overlay,
}: {
  e: Editor;
  d: Design;
  r: Ratio;
  width: number;
  label: string;
  readOnly?: boolean;
  overlay?: Design;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [w, h] = dimensions[r],
    height = (width * h) / w;
  const [boxes, setBoxes] = useState<ReturnType<typeof paint>>({});
  const [edit, type] = useState(false),
    [prompt, write] = useState(""),
    [mix, blend] = useState(50);
  const [path, draw] = useState<number[][]>([]);
  const [dragging, move] = useState(false);
  const drag = useRef<{ key: Layer; x: number; y: number; px: number; py: number } | null>(null);
  const selected = !readOnly && r === e.item.ratio ? e.selection : undefined;
  const border = selected ? boxes[selected] : null;
  const active = e.tool === "Select" && !readOnly && !e.s.locked;
  const scene = e.movie ? sceneAt(d, e.time).i : -1;
  useEffect(() => {
    const redraw = () => {
      if (!ref.current) return;
      const b = paint(ref.current, d, r, e.s.media, e.time);
      setBoxes(b);
    };
    redraw();
    const { video } = sourceFrame(d, e.time, e.s.media);
    if (video instanceof HTMLVideoElement) {
      video.addEventListener("seeked", redraw);
      return () => video.removeEventListener("seeked", redraw);
    }
  }, [d, r, width, e.time, e.s.media]);
  function coords(ev: PointerEvent) {
    const rect = ev.currentTarget.getBoundingClientRect();
    return [clamp((ev.clientX - rect.left) / rect.width), clamp((ev.clientY - rect.top) / rect.height)];
  }
  function hit(x: number, y: number): Layer {
    return (
      (Object.keys(boxes) as Layer[]).reverse().find((k) => {
        const b = boxes[k]!;
        return x >= b.x && x <= b.x + b.width && y >= b.y && y <= b.y + b.height;
      }) ?? "photo"
    );
  }
  function down(ev: PointerEvent<HTMLCanvasElement>) {
    if (readOnly || e.tool === "Pan" || e.s.locked) return;
    const [x, y] = coords(ev);
    if (e.tool === "Comment") {
      e.pin(x, y);
      return;
    }
    ev.currentTarget.setPointerCapture(ev.pointerId);
    if (e.tool === "Box" || e.tool === "Brush") {
      draw([[x, y]]);
      return;
    }
    draw([]);
    const k = hit(x, y),
      b = boxes[k],
      pos = d.positions[r + ":" + k];
    const factor = k === "logo" || d.align === "left" ? 0 : d.align === "right" ? 1 : 0.5;
    drag.current = {
      key: k,
      x,
      y,
      px: pos?.x ?? (b ? b.x + b.width * factor : 0.5),
      py: pos?.y ?? b?.y ?? 0.5,
    };
    e.select(k);
    if (r !== e.item.ratio) e.commit({ ratio: r }, "Select artboard");
  }
  function onMove(ev: PointerEvent<HTMLCanvasElement>) {
    if (!ev.currentTarget.hasPointerCapture(ev.pointerId)) return;
    const [x, y] = coords(ev);
    if (e.tool === "Box" || e.tool === "Brush") {
      draw((v) => (e.tool === "Box" ? [v[0], [x, y]] : [...v, [x, y]]));
      return;
    }
    const a = drag.current;
    if (!a || (!d.photo && a.key === "photo")) return;
    move(true);
    const sign = a.key === "photo" ? -1 : 1;
    const snap = (v: number) => (Math.abs(v - 0.5) < 0.012 ? 0.5 : clamp(v));
    e.change(
      {
        positions: {
          ...d.positions,
          [r + ":" + a.key]: { x: snap(a.px + sign * (x - a.x)), y: snap(a.py + sign * (y - a.y)) },
        },
      },
      "Move " + a.key,
    );
  }
  const text = selected === "headline" || selected === "detail" || selected === "cta" ? selected : null;
  const bound = border
    ? {
        left: border.x * 100 + "%",
        top: border.y * 100 + "%",
        width: border.width * 100 + "%",
        height: border.height * 100 + "%",
      }
    : {};
  return (
    <figure className="board" style={{ width }}>
      <div className="art" style={{ height }}>
        <canvas
          ref={ref}
          aria-label={label + " preview"}
          width={Math.max(1, Math.min(w, Math.round(width * 2)))}
          height={Math.max(1, Math.min(h, Math.round(height * 2)))}
          onPointerDown={down}
          onPointerMove={onMove}
          onLostPointerCapture={() => {
            drag.current = null;
            move(false);
          }}
          onDoubleClick={() => {
            if (active && text) type(true);
          }}
        />
        {overlay && (
          <div className="overlay" style={{ clipPath: "inset(0 " + (100 - mix) + "% 0 0)" }}>
            <Mini e={e} d={overlay} r={r} />
          </div>
        )}
        {e.layout.safe && <div className="safe-zone" />}
        {e.layout.grid && <div className="thirds" />}
        {dragging && <div className="guides" />}
        {path.length > 1 && <div className="region-note">Prompt guidance only · Exact masks unavailable</div>}
        {border && <i style={bound} className="bound" />}
        {edit && text && (
          <textarea
            autoFocus
            aria-label="Edit on canvas"
            className="inline-edit"
            style={bound}
            onBlur={() => type(false)}
            onKeyDown={(x) => {
              if (x.key === "Escape") type(false);
            }}
            value={text === "headline" && scene >= 0 ? d.scenes[scene].title : d[text]}
            onChange={(ev) => e.editText(text, ev.target.value)}
          />
        )}
        {path.length > 1 && (
          <svg className="mark" viewBox="0 0 100 100" preserveAspectRatio="none">
            {e.tool === "Box" ? (
              <rect
                x={Math.min(path[0][0], path[1][0]) * 100}
                y={Math.min(path[0][1], path[1][1]) * 100}
                width={Math.abs(path[1][0] - path[0][0]) * 100}
                height={Math.abs(path[1][1] - path[0][1]) * 100}
              />
            ) : (
              <polyline points={path.map(([x, y]) => x * 100 + "," + y * 100).join(" ")} />
            )}
          </svg>
        )}
        {e.item.comments.map(
          (p, i) =>
            p.slide === e.item.slide &&
            !p.resolved && (
              <button
                key={i}
                className="pin"
                style={{ left: p.x * 100 + "%", top: p.y * 100 + "%" }}
                title={p.text}
                onClick={() => e.open("Comments")}
              >
                {i + 1}
              </button>
            ),
        )}
      </div>
      <figcaption>
        {label} · {names[r]}
      </figcaption>
      {overlay && (
        <input
          aria-label="Compare overlap"
          type="range"
          value={mix}
          onChange={(x) => blend(+x.target.value)}
        />
      )}
      {((selected && !edit) || path.length > 1) && !readOnly && !e.s.locked && (
        <form
          className="object-prompt"
          onSubmit={(ev) => {
            ev.preventDefault();
            if (!prompt) return;
            void e.send(
              "Change " +
                (path.length
                  ? "the marked region (" +
                    e.tool +
                    " coordinates relative to image " +
                    JSON.stringify(
                      path
                        .filter((_, i) => i % Math.ceil(path.length / 16) === 0)
                        .map((p) => p.map((n) => +n.toFixed(3))),
                    ) +
                    "), approximated through prompt"
                  : selected) +
                ": " +
                prompt,
            );
            write("");
          }}
        >
          <input
            placeholder={path.length ? "Describe region edit (approximate)" : "Change " + selected + "…"}
            value={prompt}
            onChange={(x) => write(x.target.value)}
          />
          <button title="Send selection edit" disabled={!prompt || e.s.busy}>
            <ArrowUp />
          </button>
          <button
            type="button"
            title="Clear selection"
            onClick={() => {
              draw([]);
              e.select(undefined);
            }}
          >
            <X />
          </button>
        </form>
      )}
    </figure>
  );
}

export function Artboards({ e }: { e: Editor }) {
  const ref = useRef<HTMLDivElement>(null);
  const [space, size] = useState([600, 500]);
  const [hand, hold] = useState(false);
  const { d, item, s } = e;
  useEffect(() => {
    const obs = new ResizeObserver(([v]) => size([v.contentRect.width, v.contentRect.height]));
    obs.observe(ref.current!);
    const down = (k: KeyboardEvent) => {
      if (
        !e.movie &&
        k.code === "Space" &&
        !(k.target as Element).closest("button,input,textarea,select,[contenteditable]")
      ) {
        k.preventDefault();
        hold(true);
      }
    };
    const up = () => hold(false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      obs.disconnect();
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [e.movie]);
  const pan = hand || e.tool === "Pan";
  const old = e.versions[e.versions[e.index].parent];
  const original = old && activeDesign(old.item, e.mode);
  const compare = e.view === "Side by side" && original;
  const views =
    e.view === "Together"
      ? (["portrait", "landscape"] as Ratio[])
      : e.view === "All"
        ? ratios
        : compare
          ? [item.ratio, item.ratio]
          : [item.ratio];
  const grid = e.view === "All";
  const cols = grid ? 2 : views.length;
  const w = (space[0] - 48 - (cols - 1) * 24) / cols,
    h = (space[1] - (grid ? 140 : 100)) / (grid ? 2 : 1);
  const blank = !d.photo && !d.headline && !d.detail && !d.cta && !d.logo && !item.clips.length;
  return (
    <div
      ref={ref}
      className={"stage" + (pan ? " pan" : "") + (e.layout.rulers ? " rulers" : "")}
      data-bg={e.layout.backdrop}
      onDragOver={(ev) => ev.preventDefault()}
      onDrop={(ev) => {
        ev.preventDefault();
        e.attach([...ev.dataTransfer.files]);
      }}
      onWheel={(ev) => {
        if (ev.ctrlKey || ev.metaKey)
          e.scale(Math.min(6, Math.max(0.15, e.zoom * (ev.deltaY > 0 ? 0.9 : 1.1))));
      }}
      onPointerDownCapture={(ev) => {
        if (pan || ev.button === 1) {
          ev.stopPropagation();
          ev.currentTarget.setPointerCapture(ev.pointerId);
        }
      }}
      onPointerMove={(ev) => {
        if (ev.currentTarget.hasPointerCapture(ev.pointerId))
          ev.currentTarget.scrollBy(-ev.movementX, -ev.movementY);
      }}
    >
      {!e.ready || s.loading || e.sent ? (
        <div className="wait" style={{ aspectRatio: dimensions[item.ratio].join("/") }}>
          {s.phase || "Opening post…"}
        </div>
      ) : blank && e.mode === "Image" && e.index === 0 ? (
        <div className="start">
          <button className="drop" onClick={() => e.input.current?.click()}>
            <FileUp />
            <strong>Drop an image or reference</strong>
            <small>Browse files or paste from the clipboard</small>
          </button>
          <div className="row">
            <button
              onClick={() => {
                e.change({ headline: "Headline" });
                e.select("headline");
              }}
            >
              <Type />
              Add text
            </button>
            <button onClick={() => e.open("Open")}>
              <FolderOpen />
              Recent work
            </button>
          </div>
        </div>
      ) : e.view === "Variants" && item.variants.length ? (
        <div className="choices">
          {item.variants.map((v, i) => (
            <button
              key={i}
              onClick={() => {
                if (e.movie) e.commit({ design: v, clips: v.scenes }, "Choose direction");
                else e.change(v, "Choose variant", false);
                e.display("Single");
              }}
            >
              <Mini e={e} d={v} />
              Direction {i + 1}
            </button>
          ))}
        </div>
      ) : (
        <div className="boards" style={{ gridTemplateColumns: "repeat(" + cols + ",auto)" }}>
          {views.map((r, i) => (
            <Canvas
              key={r + i}
              e={e}
              r={r}
              d={compare && !i ? original : d}
              overlay={e.view === "Overlay" ? original : undefined}
              width={Math.max(72, Math.min(w, (h * dimensions[r][0]) / dimensions[r][1])) * e.zoom}
              label={compare ? (i ? "Current" : "Previous") : r.charAt(0).toUpperCase() + r.slice(1)}
              readOnly={!!compare && !i}
            />
          ))}
        </div>
      )}
    </div>
  );
}
export function VersionStrip({ e }: { e: Editor }) {
  return (
    <div className="version-strip">
      <button onClick={() => e.open("Version history")}>Versions · {e.versions.length}</button>
      {e.versions.map((v, i) => (
        <button key={i} aria-pressed={e.index === i} onClick={() => e.go(i)} title={v.name}>
          <Mini e={e} d={activeDesign(v.item, e.mode)} />v{i + 1}
        </button>
      ))}
      {e.item.variants.length > 0 && <button onClick={() => e.display("Variants")}>Variants</button>}
    </div>
  );
}
export function Properties({ e }: { e: Editor }) {
  const { d, selection: k, item, s } = e;
  const field = useRef<HTMLTextAreaElement>(null);
  const text = k === "headline" || k === "detail" || k === "cta" ? k : null;
  const pos = k && d.positions[item.ratio + ":" + k];
  const scene = e.movie ? sceneAt(d, e.time).i : -1;
  return (
    <>
      {k ? (
        <section className="stack">
          <div className="spread">
            <strong>
              {k === "photo" ? "Background" : k === "cta" ? "Button" : k.charAt(0).toUpperCase() + k.slice(1)}
            </strong>
            <button title="Deselect" onClick={() => e.select(undefined)}>
              <X />
            </button>
          </div>
          {text && (
            <>
              <textarea
                ref={field}
                aria-label="Selected text"
                rows={3}
                value={text === "headline" && scene >= 0 ? d.scenes[scene].title : d[text]}
                onChange={(x) => e.editText(text, x.target.value)}
              />
              {k === "headline" && (
                <label>
                  Type size (%)
                  <input
                    type="number"
                    min={40}
                    max={180}
                    value={d.size}
                    onChange={(x) => e.change({ size: Math.min(180, Math.max(40, +x.target.value)) })}
                  />
                </label>
              )}
              <select
                aria-label="Alignment"
                value={d.align}
                onChange={(x) => e.change({ align: x.target.value as Design["align"] })}
              >
                {["left", "center", "right"].map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </>
          )}
          {k === "photo" && (
            <label>
              Shade · {d.shade}%
              <input
                type="range"
                max={95}
                value={d.shade}
                onChange={(x) => e.change({ shade: +x.target.value })}
              />
            </label>
          )}
          {pos && (
            <div className="row">
              {(["x", "y"] as const).map((a) => (
                <label key={a}>
                  {a.toUpperCase()} %
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={+(pos[a] * 100).toFixed(1)}
                    onChange={(x) =>
                      e.change({
                        positions: {
                          ...d.positions,
                          [item.ratio + ":" + k]: { ...pos, [a]: clamp(+x.target.value / 100) },
                        },
                      })
                    }
                  />
                </label>
              ))}
            </div>
          )}
          <div className="tools-row">
            <button onClick={() => (text ? e.editText(text, "") : e.change({ [k]: null }))}>
              <Trash2 />
              Remove
            </button>
            <button onClick={() => e.copy(String(d[k] || ""))}>
              <Copy />
              Copy
            </button>
            <button onClick={() => (text ? field.current?.select() : e.open("Assets"))}>Replace</button>
            <button onClick={() => e.request("Restyle the " + k + " using ")}>Restyle</button>
            {text && <button onClick={() => e.request("Rewrite the " + k + " to ")}>Rewrite</button>}
            {!text && (
              <button disabled title="Requires an upscaling model">
                Upscale
              </button>
            )}
          </div>
        </section>
      ) : (
        <section>
          <h3>Aspect ratio</h3>
          <div className="ratios">
            {ratios.map((r) => (
              <button
                key={r}
                aria-pressed={item.ratio === r}
                onClick={() => e.commit({ ratio: r }, "Resize")}
              >
                <i
                  style={{
                    aspectRatio: dimensions[r].join("/"),
                    width: r === "portrait" ? 13 : r === "feed" ? 18 : 22,
                  }}
                />
                {names[r]}
              </button>
            ))}
          </div>
          <div className="spread size">
            <small>Output size</small>
            <span>{dimensions[item.ratio].join(" × ")} px</span>
          </div>
        </section>
      )}
      <section className="stack">
        <strong>Design</strong>
        {(["background", "ink", "accent"] as const).map((v) => (
          <label key={v} className="spread color">
            {v === "ink" ? "Text" : v === "accent" ? "Button" : "Background"}
            <span>{d[v].toUpperCase()}</span>
            <input
              aria-label={v}
              type="color"
              value={d[v]}
              onChange={(x) => e.change({ [v]: x.target.value })}
            />
          </label>
        ))}
        <div className="tools-row">
          {(["headline", "detail", "cta"] as const).map((v) => (
            <button
              key={v}
              onClick={() => {
                e.select(v);
                if (!d[v])
                  e.change({
                    [v]: v === "headline" ? "Headline" : v === "detail" ? "Supporting text" : "Learn more",
                  });
              }}
            >
              <Type />
              {v === "cta" ? "Button" : v === "headline" ? "Title" : "Detail"}
            </button>
          ))}
        </div>
      </section>
      <section>
        <div className="spread">
          <strong>Style references</strong>
          <button title="Browse assets" onClick={() => e.open("Assets")}>
            <Plus />
          </button>
        </div>
        <button className="wide-button" onClick={() => e.input.current?.click()}>
          <ImagePlus />
          Add reference
        </button>
        <small>Keep a product or style reference attached for consistent edits.</small>
        <button disabled title={unavailable.seed}>
          Lock seed · unavailable
        </button>
      </section>
      <section>
        <label>
          Caption
          <textarea
            rows={4}
            maxLength={2200}
            value={d.caption}
            onChange={(ev) => e.change({ caption: ev.target.value })}
          />
        </label>
        <small>{d.caption.length} / 2,200</small>
      </section>
    </>
  );
}
