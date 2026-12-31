"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowUp,
  BookOpen,
  Braces,
  CalendarDays,
  Check,
  ChevronDown,
  CircleAlert,
  Download,
  File,
  Film,
  Image as Picture,
  Layers,
  LoaderCircle,
  Maximize,
  Minus,
  PanelBottom,
  PanelLeft,
  PanelRight,
  Paperclip,
  PlaySquare,
  Plus,
  Redo2,
  RefreshCw,
  RotateCcw,
  Save,
  Sparkles,
  Undo2,
  X,
} from "lucide-react";
import { Generator } from "@/components/generator";
import { Canvas } from "./canvas";
import { useStudio } from "./useStudio";
import { ContextPanel, Drawer, Inspector, Panel, Timeline, useLayout } from "./panels";
import { type Layer, type Ratio, type Design, duration, ratios, seek } from "./design";
import { type Format } from "./exports";
import "./studio.css";

export default function StudioPage() {
  return (
    <Suspense>
      <StudioRoute />
    </Suspense>
  );
}

function StudioRoute() {
  const params = useSearchParams();
  const id = params.get("post") || "",
    mediaId = params.get("media") || "";
  return <Studio key={id + mediaId} id={id} mediaId={mediaId} />;
}

function Studio({ id, mediaId }: { id: string; mediaId: string }) {
  const s = useStudio(id, mediaId),
    ui = useLayout();
  const { d, change, job, version, media, phase, prompt, owner, locked, busy, context } = s;
  const [view, show] = useState("Both"),
    [zoom, magnify] = useState(1);
  const [layer, select] = useState<Layer>("headline");
  const [drawer, open] = useState("");
  const [menu, dropdown] = useState(false),
    [pinned, pin] = useState(false);
  const [instagram, delivery] = useState(false);
  const [ignored, ignore] = useState(-1);
  const [time, tick] = useState(0),
    [playing, play] = useState(false);
  const [space, measure] = useState({ w: 600, h: 460 });
  const stage = useRef<HTMLDivElement>(null),
    files = useRef<HTMLInputElement>(null);
  const chat = useRef<HTMLDivElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const left = ui.visible("assistant"),
    right = ui.visible("inspector"),
    bottom = ui.visible("caption");
  const movie = d.kind !== "image";
  const previous = s.modified ? version : s.versions[version?.parent];
  const comparing = view === "Compare" && !!previous;
  useEffect(() => {
    if (view === "Compare" && !previous) show("Both");
  }, [view, previous]);
  const dual = view === "Both";
  const orientation: Ratio =
    view === "Landscape" ? "landscape" : view === "Portrait" ? "portrait" : s.orientation;
  const wide = orientation === "landscape";
  const room = Math.max(120, space.w - 44);
  const height = Math.max(120, space.h - 94);
  const stack = space.w < 420 && space.h > 340 && dual;
  const base =
    stack && dual
      ? Math.min(room / 1.66, (height - 25) / 2.72)
      : dual
        ? Math.min((room - 26) / 2.66, height * 0.5625)
        : Math.min((room - (comparing ? 26 : 0)) / (comparing ? 2 : 1), height * (wide ? 16 / 9 : 9 / 16));
  const edit = !busy && !locked;
  const canSubmit = edit && owner && !!s.profile;
  const asset = (key: string) => s.library.find((a) => a.id === key);
  const current = movie && d.photo ? media[d.photo] : null;
  const suggestion = version?.suggestion && s.index !== ignored && edit;
  const studioName = job?.input.brief || context?.business.name || "Untitled post";
  const phases = [
    "Reading brand and references",
    "Writing copy and planning layout",
    "Generating artwork",
    "Encoding",
  ];
  const generated = s.records.some((r) => r.type === "image");
  const writing = s.chain.some((v) => v.reply);
  function scrub(t: number) {
    play(false);
    tick(t);
  }
  useEffect(() => {
    const observer = new ResizeObserver(([entry]) =>
      measure({ w: entry.contentRect.width, h: entry.contentRect.height }),
    );
    observer.observe(stage.current!);
    return () => observer.disconnect();
  }, []);
  useEffect(() => {
    if (chat.current) chat.current.scrollTop = chat.current.scrollHeight;
  }, [s.index, phase, left]);
  useEffect(() => {
    scrub(0);
  }, [s.index, d.kind]);
  useEffect(() => {
    if (busy) play(false);
  }, [busy]);
  useEffect(() => {
    if (!(current instanceof HTMLVideoElement) || busy) return;
    if (playing) {
      current.loop = true;
      void current.play().catch(() => play(false));
    } else void seek(current, time).catch((e) => s.report(e.message));
    return () => current.pause();
  }, [current, playing, busy, playing ? 0 : time]);
  useEffect(() => {
    if (!playing) return;
    const start = performance.now() - time * 1000;
    let frame = 0;
    function animate(now: number) {
      tick(((now - start) / 1000) % duration(d));
      frame = requestAnimationFrame(animate);
    }
    frame = requestAnimationFrame(animate);
    return () => cancelAnimationFrame(frame);
  }, [playing, d]);
  useEffect(() => {
    function close(e: PointerEvent) {
      if (!menuRef.current?.contains(e.target as Node)) {
        dropdown(false);
        pin(false);
      }
    }
    function keyboard(e: KeyboardEvent) {
      if (e.key === "Escape") {
        dropdown(false);
        pin(false);
        if (ui.focus) ui.maximize();
      }
      if (
        !(e.ctrlKey || e.metaKey) ||
        ["INPUT", "TEXTAREA", "SELECT"].includes((e.target as Element).tagName)
      )
        return;
      if (e.key === "s" && owner && edit) {
        e.preventDefault();
        void s.submit("save");
      }
      if (e.key === "z" && !busy) {
        e.preventDefault();
        if (e.shiftKey) s.redo();
        else s.undo();
      }
      if (e.key === "b") {
        e.preventDefault();
        ui.toggle("assistant");
      }
    }
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", keyboard);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", keyboard);
    };
  });
  function choose(key: Layer) {
    select(key);
    if (!right && !ui.compact) ui.toggle("inspector");
  }
  function switchView(v: string) {
    show(v);
    if (v === "Portrait" || v === "Landscape") s.orient(v === "Portrait" ? "portrait" : "landscape");
    magnify(1);
  }
  function send(text = prompt, again = false) {
    if (!text.trim() || !canSubmit) return;
    if (!left) ui.toggle("assistant");
    void s.submit("generate", text, again);
  }
  function useAsset(key: string, mode: "logo" | "photo" | "reference") {
    const refs = s.refs.includes(key) ? s.refs : [...s.refs, key];
    if (refs.length > 8) {
      open("");
      s.report("Use up to eight references.");
      return;
    }
    change(
      mode === "reference"
        ? {}
        : mode === "logo"
          ? { logo: key }
          : { photo: key, kind: asset(key)?.mime === "video/mp4" ? "video" : d.kind },
      refs,
    );
    open("");
  }
  const ratioOptions = (
    <div className="row tabs">
      {ratios.map((r) => (
        <button key={r} aria-pressed={s.orientation === r} onClick={() => s.orient(r)}>
          {r}
        </button>
      ))}
    </div>
  );
  const formats: [Format, string][] = movie
    ? [
        ["mp4", "Video · MP4"],
        ["png", "Cover · PNG"],
      ]
    : [
        ["psd", "Layered Photoshop · PSD"],
        ["png", "Image · PNG"],
        ["jpg", "Image · JPG"],
      ];
  const options: [Format, string][] = [...formats, ["txt", "Caption · TXT"], ["zip", "Everything · ZIP"]];
  const thumbnails = (keys: string[]) =>
    keys.map((key) => {
      const a = asset(key),
        el = media[key];
      return (
        <div className="thumb" key={key} title={a?.label}>
          <button onClick={() => open("References")} aria-label={a?.label}>
            {el instanceof HTMLImageElement ? (
              <img alt={a?.label} src={el.src} />
            ) : a?.mime === "video/mp4" ? (
              <Film />
            ) : (
              <File />
            )}
          </button>
          {edit && (
            <button
              aria-label={"Remove " + a?.label}
              onClick={() =>
                change(
                  { ...(d.photo === key ? { photo: null } : {}), ...(d.logo === key ? { logo: null } : {}) },
                  s.refs.filter((v) => v !== key),
                )
              }
            >
              <X />
            </button>
          )}
        </div>
      );
    });
  function board(design: Design, r: Ratio, width: number, label: string, readOnly = false) {
    return (
      <Canvas
        key={label}
        design={design}
        ratio={r}
        width={width * zoom}
        time={time}
        label={label}
        media={media}
        select={choose}
        change={edit && !readOnly ? change : undefined}
      />
    );
  }
  const inspector = <Inspector d={d} time={time} change={change} selected={layer} select={select} />;
  return (
    <main className="studio">
      <header className="topbar">
        <Link href="/" className="studio-brand">
          Syntax<span>AI</span>
        </Link>
        <Link
          href={context ? "/calendar" + (s.when ? "?date=" + s.when.slice(0, 10) : "") : "/"}
          className="back"
        >
          <ArrowLeft />
          {context ? "Calendar" : "Home"}
        </Link>
        <strong title={studioName}>{studioName}</strong>
        <small>
          {s.index < 0 ? "New" : "v" + (s.index + 1)}
          {s.dirty ? " •" : ""}
        </small>
        <div className="row">
          <button title="Undo" disabled={busy || !s.canUndo} onClick={s.undo}>
            <Undo2 />
          </button>
          <button title="Redo" disabled={busy || !s.canRedo} onClick={s.redo}>
            <Redo2 />
          </button>
        </div>
        <div className="row layout-controls">
          <button title="Toggle assistant" aria-pressed={left} onClick={() => ui.toggle("assistant")}>
            <PanelLeft />
          </button>
          <button title="Toggle caption" aria-pressed={bottom} onClick={() => ui.toggle("caption")}>
            <PanelBottom />
          </button>
          <button title="Toggle inspector" aria-pressed={right} onClick={() => ui.toggle("inspector")}>
            <PanelRight />
          </button>
          <button title="Focus canvas" aria-pressed={ui.focus} onClick={ui.maximize}>
            <Maximize />
          </button>
          <button title="Reset layout" onClick={ui.reset}>
            <RotateCcw />
          </button>
        </div>
        <button onClick={() => open("Context")} title="Context">
          <Braces />
          <span>Context</span>
        </button>
        <div
          className="download"
          ref={menuRef}
          onMouseEnter={() => dropdown(true)}
          onMouseLeave={() => {
            if (!pinned) dropdown(false);
          }}
        >
          <button
            className="soft"
            aria-expanded={menu}
            title="Download"
            onClick={() => {
              pin(!pinned);
              dropdown(!pinned);
            }}
          >
            <Download />
            <span>Download</span>
            <ChevronDown />
          </button>
          {menu && (
            <div className="export-menu">
              <b>Download as</b>
              {ratioOptions}
              {options.map(([f, label]) => (
                <button
                  key={f}
                  disabled={busy || (f === "txt" && !d.caption)}
                  onClick={() => {
                    dropdown(false);
                    pin(false);
                    void s.saveFile(f);
                  }}
                >
                  <Download />
                  {label}
                </button>
              ))}
              {owner && (
                <button
                  disabled={busy}
                  onClick={() => {
                    dropdown(false);
                    pin(false);
                    void s.saveFile(movie ? "mp4" : "jpg", true);
                  }}
                >
                  <Save />
                  Save to library
                </button>
              )}
            </div>
          )}
        </div>
      </header>
      <div
        className="workbench"
        style={{
          gridTemplateColumns:
            (left && !ui.compact ? "min(" + ui.layout.left + "px,36vw) " : "") +
            "minmax(0,1fr)" +
            (right && !ui.compact ? " min(" + ui.layout.right + "px,36vw)" : ""),
          gridTemplateRows:
            "minmax(0,1fr) " +
            (bottom ? "min(" + Math.max(ui.layout.bottom, movie ? 142 : 90) + "px,38dvh)" : "0"),
        }}
      >
        {left && (
          <aside className="assistant">
            <div className="panel-title">
              <Sparkles />
              Design assistant
              <button title="Minimize assistant" onClick={() => ui.toggle("assistant")}>
                <Minus />
              </button>
            </div>
            <div className="messages" ref={chat}>
              {job?.input.brief && job.input.brief !== s.chain.find((v) => v.instruction)?.instruction && (
                <div className="brief">
                  <b>Post brief</b>
                  <p>{job.input.brief}</p>
                  {job.result?.visual_brief && <p>{job.result.visual_brief}</p>}
                </div>
              )}
              {job?.reason && <p className="warning">{job.reason}</p>}
              {!s.chain.some((v) => v.reply) && (
                <div className="intro">
                  <div className="spark">
                    <Sparkles />
                  </div>
                  <h2>{job ? "What would you change?" : "What are we making?"}</h2>
                  <p>
                    {owner
                      ? "Describe the audience, the offer and the look. Attach a photo to guide the design."
                      : "Edit and export here. Sign in as an owner to generate designs and save posts."}
                  </p>
                  {owner && !s.profile && !s.loading && <Link href="/brand">Set up your brand →</Link>}
                  {!context && <Link href="/">Sign in →</Link>}
                </div>
              )}
              {s.chain
                .filter((v) => v.reply)
                .map((v, i) => (
                  <div className="turn" key={i}>
                    <div className="user-text">{v.instruction}</div>
                    {v.refs.length > 0 && <small>{v.refs.map((k) => asset(k)?.label).join(" · ")}</small>}
                    <b>
                      <Sparkles /> SyntaxAI
                    </b>
                    <p>{v.reply}</p>
                  </div>
                ))}
              {phase && (
                <div className="working">
                  <LoaderCircle />
                  {phase}
                </div>
              )}
              {suggestion && (
                <div className="suggestion">
                  {version.suggestion}
                  <div className="row">
                    <button className="soft" onClick={() => send(version.suggestion)}>
                      Apply
                    </button>
                    <button onClick={() => ignore(s.index)}>Ignore</button>
                  </div>
                </div>
              )}
            </div>
            {ui.divider("left")}
          </aside>
        )}
        <section className="stage">
          <div className="stage-tools">
            <div className="row tabs">
              {["Both", "Portrait", "Landscape", "Compare"].map((v) => (
                <button
                  key={v}
                  aria-pressed={v === view}
                  disabled={v === "Compare" && !previous}
                  onClick={() => switchView(v)}
                >
                  {v}
                </button>
              ))}
            </div>
            <div className="row">
              <button title="Zoom out" onClick={() => magnify(Math.max(0.3, zoom - 0.1))}>
                <Minus />
              </button>
              <small>{Math.round(zoom * 100)}%</small>
              <button title="Zoom in" onClick={() => magnify(Math.min(4, zoom + 0.1))}>
                <Plus />
              </button>
              <button onClick={() => magnify(1)}>Fit</button>
            </div>
          </div>
          <div className="viewport" ref={stage}>
            <div className={"boards" + (stack ? " stacked" : "")}>
              {dual ? (
                <>
                  {board(d, "portrait", base, "Portrait")}
                  {board(d, "landscape", base * 1.66, "Landscape")}
                </>
              ) : (
                <>
                  {comparing && board(previous.design, orientation, base, "Before", true)}
                  {board(d, orientation, base, comparing ? "Current" : view)}
                </>
              )}
            </div>
          </div>
          <div className="footnote">
            {locked ? (
              "Read only"
            ) : ui.compact ? (
              <button onClick={() => ui.toggle("inspector")}>
                <Layers />
                Edit selected layer
              </button>
            ) : (
              "Click to edit · Drag to reposition"
            )}
          </div>
        </section>
        {right && (
          <aside className="side">
            <div className="panel-title">
              <Layers />
              Inspector
              <button title="Minimize inspector" onClick={() => ui.toggle("inspector")}>
                <Minus />
              </button>
            </div>
            <div className="scroll">
              <Panel name="Agents">
                {["Brand context", "Copy & layout", "Artwork", "Video"].map((name, i) => {
                  const active =
                    !!phase &&
                    (phase.startsWith(phases[i]) || (i === 1 && phase.startsWith("Checking copy")));
                  const done = [
                    writing || !!s.records.length,
                    writing || !!job?.result?.records?.length,
                    generated,
                    false,
                  ][i];
                  return (
                    <div className="agent" key={name}>
                      {active ? <LoaderCircle /> : done ? <Check /> : <i />}
                      {name}
                      <small>
                        {active ? "Working" : done ? "Complete" : i === 3 && movie ? "Local preview" : "Idle"}
                      </small>
                    </div>
                  );
                })}
              </Panel>
              {edit && (
                <Panel key={layer} name="Layers">
                  {inspector}
                </Panel>
              )}
              <Panel name={"Versions · " + s.versions.length}>
                {!s.versions.length && <p>Save or generate to start a history.</p>}
                {s.versions.map((v, i) => (
                  <button
                    className="version"
                    key={i}
                    aria-pressed={s.index === i}
                    disabled={busy}
                    onClick={() => {
                      if (!s.modified || window.confirm("Discard unsaved changes to switch versions?"))
                        s.restore(i);
                    }}
                  >
                    <strong>v{i + 1}</strong>
                    <span>{v.label}</span>
                    {v.parent >= 0 && v.parent !== i - 1 && <small>↳ v{v.parent + 1}</small>}
                  </button>
                ))}
              </Panel>
              <Panel name="References">
                <div className="thumbnails">
                  {thumbnails(s.refs)}
                  {edit && (
                    <button title="Add reference" onClick={() => files.current?.click()}>
                      <Plus />
                    </button>
                  )}
                </div>
                {edit && <button onClick={() => open("References")}>Browse files →</button>}
              </Panel>
              {owner && (
                <Panel name="Media tools" initial={false}>
                  <button onClick={() => open("Generate image")}>Generate image</button>
                  <button onClick={() => open("Render reel")}>Render narrated reel</button>
                </Panel>
              )}
            </div>
            {ui.divider("right")}
          </aside>
        )}
        {bottom && (
          <div className="lower">
            {ui.divider("bottom")}
            <div className="type-choice">
              <b>Output type</b>
              <div className="row tabs">
                {(["image", "video", "reel"] as Design["kind"][]).map((kind, i) => {
                  const Icon = [Picture, Film, PlaySquare][i];
                  return (
                    <button
                      key={kind}
                      disabled={!edit}
                      aria-pressed={d.kind === kind}
                      onClick={() => {
                        change({
                          kind,
                          scenes:
                            kind !== "image" && !d.scenes.length
                              ? [{ title: d.headline, seconds: 4 }]
                              : d.scenes,
                        });
                        if (kind === "reel") s.orient("portrait");
                      }}
                    >
                      <Icon />
                      {kind}
                    </button>
                  );
                })}
              </div>
            </div>
            <div className="caption">
              <div className="spread">
                <b>Caption</b>
                <small>{d.caption.length} / 2200</small>
                <button title="Minimize caption" onClick={() => ui.toggle("caption")}>
                  <Minus />
                </button>
              </div>
              <textarea
                readOnly={!edit}
                aria-label="Caption"
                placeholder="Write a caption or ask the assistant…"
                maxLength={2200}
                value={d.caption}
                onChange={(e) => change({ caption: e.target.value })}
              />
            </div>
            {movie && (
              <Timeline
                d={d}
                time={time}
                change={change}
                playing={playing}
                scrub={scrub}
                toggle={() => play(!playing)}
              />
            )}
          </div>
        )}
      </div>
      {s.error && (
        <div className="alert" role="alert">
          <CircleAlert />
          {s.error}
          <button aria-label="Dismiss" onClick={() => s.report("")}>
            <X />
          </button>
        </div>
      )}
      {phase && !left && (
        <div className="working">
          <LoaderCircle />
          {phase}
        </div>
      )}
      <input
        type="file"
        multiple
        hidden
        ref={files}
        aria-label="Upload references"
        accept="image/jpeg,image/png,image/webp,video/mp4,application/pdf,.txt,.md"
        onChange={(e) => {
          if (e.target.files?.length) s.attach([...e.target.files]);
          e.target.value = "";
        }}
      />
      {!locked && (
        <form
          className="prompt"
          onSubmit={(e) => {
            e.preventDefault();
            send();
          }}
        >
          <button type="button" title="Attach" disabled={!edit} onClick={() => files.current?.click()}>
            <Paperclip />
            <span>Attach{s.refs.length ? " · " + s.refs.length : ""}</span>
          </button>
          {context && (
            <button type="button" onClick={() => open("Brand kit")} title="Brand kit">
              <BookOpen />
              <span>Brand kit</span>
            </button>
          )}
          <textarea
            rows={1}
            aria-label="Describe a change"
            value={prompt}
            maxLength={3000}
            placeholder={owner ? "Describe a change…" : "Sign in to use the design assistant"}
            disabled={!owner || busy}
            onChange={(e) => s.write(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                send();
              }
            }}
          />
          <button className="send" disabled={!canSubmit || !prompt.trim()} title="Send">
            <ArrowUp />
          </button>
        </form>
      )}
      <footer>
        {owner && !locked && (
          <label>
            <CalendarDays />
            <input
              aria-label="Scheduled time"
              type="datetime-local"
              disabled={busy}
              value={s.when}
              onChange={(e) => s.schedule(e.target.value)}
            />
          </label>
        )}
        <small role="status">
          <i />
          {s.loading
            ? "Loading"
            : locked
              ? job?.status || "Post unavailable"
              : s.dirty
                ? "Unsaved changes"
                : job
                  ? "In review"
                  : owner
                    ? "New draft"
                    : "Local only"}
        </small>
        <div className="row">
          {owner && !locked ? (
            <>
              <button disabled={busy} onClick={() => s.submit("save")}>
                <Save />
                Save draft
              </button>
              <button
                disabled={!canSubmit}
                onClick={() =>
                  send(
                    prompt ||
                      [...s.chain].reverse().find((v) => v.instruction)?.instruction ||
                      job?.input.brief ||
                      "Rework this design with new imagery.",
                    true,
                  )
                }
              >
                <RefreshCw />
                Regenerate
              </button>
              <button
                className="approve"
                disabled={!canSubmit}
                onClick={() => {
                  delivery(false);
                  open("Approve post");
                }}
              >
                <Check />
                Approve
              </button>
            </>
          ) : (
            <Link href={context ? "/reviews" : "/"}>{context ? "Back to reviews" : "Sign in"} →</Link>
          )}
        </div>
      </footer>
      {drawer && (
        <Drawer name={drawer} close={() => open("")}>
          {drawer === "Context" ? (
            <ContextPanel records={s.records} project={s.project} copyFiles={s.copyWithFiles} />
          ) : drawer === "Approve post" ? (
            <>
              <p>Choose the version to put on the calendar. Both layouts stay in Studio.</p>
              {ratioOptions}
              <p>{s.when ? new Date(s.when).toLocaleString() : "Today · now"}</p>
              <p>{d.caption || "Add a caption before approving."}</p>
              <label className="row">
                <input type="checkbox" checked={instagram} onChange={(e) => delivery(e.target.checked)} />{" "}
                Schedule Instagram delivery
              </label>
              <button
                className="approve"
                disabled={!d.caption.trim()}
                onClick={() => {
                  open("");
                  void s.submit("approve", "", false, instagram);
                }}
              >
                {instagram ? "Approve Instagram delivery" : "Approve and return to calendar"}
              </button>
            </>
          ) : drawer === "Generate image" || drawer === "Render reel" ? (
            <div className="workspace tools">
              <Generator kind={drawer === "Render reel" ? "video" : "image"} />
            </div>
          ) : (
            <>
              {drawer === "Brand kit" &&
                (s.profile ? (
                  <>
                    <pre>{JSON.stringify(s.profile.data, null, 2)}</pre>
                    {s.profile.data.logo_id && (
                      <button onClick={() => useAsset(s.profile!.data.logo_id!, "logo")}>
                        Apply brand logo
                      </button>
                    )}
                  </>
                ) : (
                  <Link href="/brand">Create brand profile →</Link>
                ))}
              <p>
                Attach up to eight files. The assistant receives file names and up to 8,000 characters from
                each text file or PDF. Artwork uses up to four images, including the current background. MP4
                clips play as silent backgrounds.
              </p>
              {edit && (
                <button
                  onClick={() => {
                    open("");
                    files.current?.click();
                  }}
                >
                  <Plus />
                  Upload files
                </button>
              )}
              {s.library.map((a) => (
                <div key={a.id} className="file-row">
                  <span>{a.label}</span>
                  {edit && (
                    <div className="row">
                      {!s.refs.includes(a.id) && (
                        <button onClick={() => useAsset(a.id, "reference")}>Reference</button>
                      )}
                      {a.mime.startsWith("image") && (
                        <button onClick={() => useAsset(a.id, "logo")}>Logo</button>
                      )}
                      {/^(image|video)/.test(a.mime) && (
                        <button onClick={() => useAsset(a.id, "photo")}>Background</button>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </>
          )}
        </Drawer>
      )}
    </main>
  );
}
