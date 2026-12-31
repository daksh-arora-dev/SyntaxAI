import { useEffect, useRef, useState, type ReactNode } from "react";
import { Check, ChevronDown, Copy, Minus, Pause, Play, Plus, X } from "lucide-react";
import { duration, sceneAt, type Design, type Layer, type Trace } from "./design";

const defaults = { left: 286, right: 250, bottom: 125, assistant: true, inspector: true, caption: true };
export function useLayout() {
  const [layout, set] = useState(defaults);
  const [compact, narrow] = useState(false);
  const [mobile, open] = useState("");
  const [focus, focusOn] = useState(false);
  const [loaded, ready] = useState(false);
  useEffect(() => {
    try {
      set({ ...defaults, ...JSON.parse(localStorage.getItem("studio.panels") || "{}") });
    } catch {}
    function resize() {
      narrow(innerWidth < 960);
    }
    resize();
    window.addEventListener("resize", resize);
    ready(true);
    return () => window.removeEventListener("resize", resize);
  }, []);
  useEffect(() => {
    if (loaded)
      try {
        localStorage.setItem("studio.panels", JSON.stringify(layout));
      } catch {}
  }, [loaded, layout]);
  const visible = (k: "assistant" | "inspector" | "caption") =>
    !focus && (compact && k !== "caption" ? mobile === k : layout[k]);
  function toggle(k: "assistant" | "inspector" | "caption") {
    focusOn(false);
    if (compact && k !== "caption") open(mobile === k ? "" : k);
    else set((v) => ({ ...v, [k]: !v[k] }));
  }
  function divider(key: "left" | "right" | "bottom") {
    const vertical = key !== "bottom";
    const min = vertical ? 220 : 90;
    function adjust(value: number) {
      const max = vertical ? Math.min(530, innerWidth * 0.36) : Math.max(90, innerHeight * 0.46);
      set((v) => ({ ...v, [key]: Math.max(min, Math.min(max, value)) }));
    }
    return (
      <div
        role="separator"
        tabIndex={0}
        aria-label={"Resize " + key}
        aria-valuenow={layout[key]}
        aria-orientation={vertical ? "vertical" : "horizontal"}
        className={"divider " + key}
        onDoubleClick={() => adjust(defaults[key])}
        onKeyDown={(e) => {
          if (e.key.startsWith("Arrow")) {
            e.preventDefault();
            adjust(
              layout[key] +
                (["ArrowRight", "ArrowDown"].includes(e.key) ? 16 : -16) * (key === "left" ? 1 : -1),
            );
          }
        }}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          const start = vertical ? e.clientX : e.clientY;
          const el = e.currentTarget;
          el.onpointermove = (ev) =>
            adjust(layout[key] + ((vertical ? ev.clientX : ev.clientY) - start) * (key === "left" ? 1 : -1));
          el.onlostpointercapture = () => {
            el.onpointermove = null;
          };
        }}
      />
    );
  }
  return {
    layout,
    visible,
    toggle,
    compact,
    focus,
    divider,
    reset: () => {
      set(defaults);
      focusOn(false);
      open("");
    },
    maximize: () => {
      focusOn(!focus);
      open("");
    },
  };
}

export function Panel({
  name,
  children,
  initial = true,
}: {
  name: string;
  children: ReactNode;
  initial?: boolean;
}) {
  const [expanded, set] = useState(initial);
  return (
    <section className="fold">
      <button className="panel-title" aria-expanded={expanded} onClick={() => set(!expanded)}>
        <ChevronDown size={14} style={{ transform: expanded ? "" : "rotate(-90deg)" }} />
        {name}
      </button>
      {expanded && <div className="inside">{children}</div>}
    </section>
  );
}

export function Drawer({ name, close, children }: { name: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog
      className="studio-drawer"
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div>
        <header>
          <strong>{name}</strong>
          <button onClick={close} aria-label="Close">
            <X />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}

function CopyButton({ value, title = "Copy" }: { value: unknown; title?: string }) {
  const [label, set] = useState(title);
  return (
    <button
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(
            typeof value === "string" ? value : JSON.stringify(value, null, 2),
          );
          set("Copied");
        } catch {
          set("Copy blocked");
        }
        setTimeout(() => set(title), 1800);
      }}
    >
      {label === "Copied" ? <Check /> : <Copy />}
      {label}
    </button>
  );
}
export function ContextPanel({
  records,
  project,
  copyFiles,
}: {
  records: Trace[];
  project: Record<string, unknown>;
  copyFiles: () => Promise<void>;
}) {
  const [copy, setCopy] = useState("Copy with image inputs");
  const [tab, set] = useState("Chat AI");
  const selected = records.filter((r) => r.type === (tab === "Chat AI" ? "chat" : "image"));
  const sections: [string, unknown][] =
    tab === "Project"
      ? Object.entries(project).filter(([key]) => key !== "requests")
      : tab === "Video"
        ? [["Browser renderer · no video model request", project.renderer]]
        : selected.flatMap((r, i) => {
            const items: [string, unknown][] = [["Request " + (i + 1), r.request]];
            if (r.type === "chat") {
              const messages = r.request.messages as { content: string }[];
              if (messages) {
                items.push(["System prompt", messages[0].content]);
                try {
                  items.push(...Object.entries(JSON.parse(messages[1].content)));
                } catch {}
              }
            }
            if (r.response) items.push(["Response", r.response]);
            return items;
          });
  return (
    <>
      <div className="row tabs">
        {["Chat AI", "Image AI", "Video", "Project"].map((t) => (
          <button key={t} aria-pressed={tab === t} onClick={() => set(t)}>
            {t}
          </button>
        ))}
      </div>
      <p>
        Requests on this branch appear in order. Binary inputs are identified by asset ID and SHA-256. Project
        includes unsent edits.
      </p>
      <div className="row">
        <CopyButton value={project} title="Copy all" />
        {records.some((v) => v.type === "image") && (
          <button
            onClick={async () => {
              setCopy("Preparing…");
              try {
                await copyFiles();
                setCopy("Copied with files");
              } catch {
                setCopy("Copy failed · retry");
              }
            }}
          >
            {copy}
          </button>
        )}
      </div>
      {!sections.length && <p>No recorded requests for this model.</p>}
      {sections.map(([k, v], i) => (
        <div key={tab + i} className="request-section">
          <div className="spread">
            <strong>{k}</strong>
            <CopyButton value={v} />
          </div>
          <pre>{typeof v === "string" ? v : JSON.stringify(v, null, 2)}</pre>
        </div>
      ))}
    </>
  );
}

export function Inspector({
  d,
  change,
  selected,
  select,
  time,
}: {
  d: Design;
  change: (p: Partial<Design>) => void;
  selected: Layer;
  select: (key: Layer) => void;
  time: number;
}) {
  const index = d.kind === "image" ? -1 : sceneAt(d, time).i;
  const scene = selected === "headline" && index !== -1;
  return (
    <div className="inspector">
      <select aria-label="Layer" value={selected} onChange={(e) => select(e.target.value as Layer)}>
        <option value="headline">{index === -1 ? "Headline" : "Scene title"}</option>
        <option value="detail">Detail</option>
        <option value="cta">Button text</option>
        <option value="photo">Background</option>
        <option value="logo">Logo</option>
      </select>
      {selected === "photo" || selected === "logo" ? (
        <>
          {d[selected] && <button onClick={() => change({ [selected]: null })}>Remove {selected}</button>}
          <label>
            Shade {d.shade}%
            <input
              type="range"
              max={95}
              value={d.shade}
              onChange={(e) => change({ shade: +e.target.value })}
            />
          </label>
        </>
      ) : (
        <>
          <textarea
            aria-label="Layer text"
            placeholder={"Add " + selected}
            value={scene ? d.scenes[index].title : d[selected]}
            maxLength={selected === "cta" ? 60 : selected === "detail" ? 240 : 160}
            onChange={(e) =>
              change(
                scene
                  ? { scenes: d.scenes.map((s, i) => (i === index ? { ...s, title: e.target.value } : s)) }
                  : { [selected]: e.target.value },
              )
            }
          />
          <div className="row tabs">
            {(["left", "center", "right"] as const).map((align) => (
              <button key={align} onClick={() => change({ align })} aria-pressed={align === d.align}>
                {align}
              </button>
            ))}
          </div>
          <label>
            Headline size {d.size}%
            <input
              type="range"
              min={40}
              max={180}
              value={d.size}
              onChange={(e) => change({ size: +e.target.value })}
            />
          </label>
        </>
      )}
      <div className="spread">
        {(["ink", "accent", "background"] as const).map((key) => (
          <label key={key}>
            <input type="color" value={d[key]} onChange={(e) => change({ [key]: e.target.value })} />
            {key}
          </label>
        ))}
      </div>
      {!!Object.keys(d.positions).length && (
        <button onClick={() => change({ positions: {} })}>Reset positions</button>
      )}
    </div>
  );
}

export function Timeline({
  d,
  change,
  time,
  scrub,
  playing,
  toggle,
}: {
  d: Design;
  change: (d: Partial<Design>) => void;
  time: number;
  scrub: (t: number) => void;
  playing: boolean;
  toggle: () => void;
}) {
  const current = sceneAt(d, time).i,
    scenes = d.scenes;
  return (
    <div className="timeline">
      <button aria-label={playing ? "Pause" : "Play"} onClick={toggle}>
        {playing ? <Pause /> : <Play />}
        {time.toFixed(1)}s
      </button>
      <input
        type="range"
        aria-label="Playhead"
        min={0}
        max={duration(d)}
        step={0.01}
        value={time}
        onChange={(e) => scrub(+e.target.value)}
      />
      {scenes.map((s, i) => (
        <button
          key={i}
          aria-pressed={current === i}
          onClick={() => scrub(scenes.slice(0, i).reduce((n, j) => n + j.seconds, 0))}
        >
          S{i + 1} {s.title.slice(0, 14)}
        </button>
      ))}
      {scenes[current] && (
        <>
          <input
            type="number"
            aria-label="Scene duration in seconds"
            value={scenes[current].seconds}
            min={1}
            max={15}
            onChange={(e) => {
              change({
                scenes: scenes.map((s, i) =>
                  current === i
                    ? { ...s, seconds: Math.min(15, Math.max(1, Math.floor(+e.target.value))) }
                    : s,
                ),
              });
              scrub(sceneAt(d, time).start);
            }}
          />
          s
        </>
      )}
      <button
        disabled={scenes.length >= 8}
        aria-label="Add scene"
        onClick={() => {
          change({ scenes: [...scenes, { title: d.headline, seconds: 3 }] });
          scrub(scenes.length ? duration(d) : 0);
        }}
      >
        <Plus />
      </button>
      {scenes.length > 1 && (
        <button
          aria-label="Remove scene"
          onClick={() => {
            change({ scenes: scenes.filter((_, i) => i !== current) });
            scrub(0);
          }}
        >
          <Minus />
        </button>
      )}
    </div>
  );
}
