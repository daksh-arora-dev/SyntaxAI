"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import {
  Image as Photo,
  GalleryHorizontalEnd,
  PanelTop,
  AlignLeft,
  Clapperboard,
  Video,
  CalendarClock,
  Download,
  Plus,
  Minus,
  ChevronDown,
  Check,
  PanelLeftClose,
  PanelRightClose,
  FolderOpen,
  MessageSquare,
  Undo2,
  Redo2,
  FileUp,
  MousePointer2,
  Hand,
  SquareDashed,
  Brush,
  Maximize,
  CodeXml,
  X,
} from "lucide-react";
import { type Editor, type Format, useEditor, formats, examples, names } from "./editor";
import { ratios, dimensions } from "./design";
import { Dialogs, stateLabel } from "./review";
import { render } from "./exports";
import { VideoWorkspace, VideoProperties } from "./timeline";
import { Slides, PublishingProperties, NetworkSelect, Feed, Writing, caption } from "./publishing";
import { Mini, Artboards, VersionStrip, Properties } from "./canvas";
import { ExportDialog } from "./export-dialog";
import { Conversation } from "./conversation";
import { Menus, Split, Toggles, Modal } from "./panels";
import "@fontsource/ibm-plex-sans/400.css";
import "@fontsource/ibm-plex-sans/500.css";
import "@fontsource/ibm-plex-sans/600.css";
import "./studio.css";

export default function StudioPage() {
  return (
    <Suspense>
      <Route />
    </Suspense>
  );
}
function Route() {
  const q = useSearchParams(),
    id = q.get("post") || "",
    asset = q.get("media") || "",
    local = q.get("local") || "";
  return <Workspace key={id + asset + local} id={id} asset={asset} local={local} />;
}
const icons = [Photo, GalleryHorizontalEnd, PanelTop, AlignLeft, Clapperboard, Video];
function Workspace({ id, asset, local }: { id: string; asset: string; local: string }) {
  const e = useEditor(id, asset, local);
  const { s, mode, layout, viewport, focus, project, open, dialog, change, item, d } = e;
  const left = !focus && (viewport < 860 ? e.drawer === "chat" : layout.chat),
    right = !focus && (viewport < 1280 ? e.drawer === "properties" : layout.properties);
  const [title, rename] = useState("");
  function action(label: string) {
    if (label === "Fullscreen") {
      if (document.fullscreenElement) void document.exitFullscreen();
      else
        document
          .querySelector(".studio")
          ?.requestFullscreen()
          .catch(() => e.tell("Fullscreen unavailable"));
      return;
    }
    if (label === "Presentation mode") {
      e.maximize(true);
      action("Fullscreen");
      return;
    }
    if (label === "Copy caption" || label === "Copy prompt")
      return void e.copy(label === "Copy prompt" ? s.prompt : caption(e));
    if (label === "Import assets") return e.input.current?.click();
    if (label === "Copy as image") {
      void render(d, item.ratio, s.media, "png", () => {})
        .then((file) => navigator.clipboard.write([new ClipboardItem({ "image/png": file })]))
        .then(() => e.tell("Copied image"))
        .catch(() => e.tell("Clipboard blocked. Use Export to save a PNG."));
      return;
    }
    if (["Cut", "Copy", "Paste"].includes(label)) {
      const k = e.selection;
      const text = k === "headline" || k === "detail" || k === "cta" ? k : null;
      const update = (v: string) =>
        text
          ? e.editText(text, v)
          : mode === "Text post"
            ? e.commit({ writing: v }, "Paste text")
            : change({ caption: v });
      if (label === "Paste") {
        navigator.clipboard
          .read()
          .then(async (data) => {
            for (const entry of data) {
              const type = entry.types.find((v) => v.startsWith("image/"));
              if (type) {
                e.attach([new File([await entry.getType(type)], "Clipboard.png", { type })]);
                return;
              }
            }
            update(await navigator.clipboard.readText());
          })
          .catch(() => e.tell("Paste from the clipboard inside the brief."));
        return;
      }
      navigator.clipboard
        .writeText(text ? d[text] : caption(e))
        .then(() => {
          if (label === "Cut") update("");
          e.tell("Copied");
        })
        .catch(() => e.tell("Clipboard access unavailable"));
      return;
    }
    if (label === "Make variants") {
      e.count(2);
      e.request("Create two distinct variations of the current " + mode.toLowerCase() + ". ");
      return;
    }
    if (label === "Rename") rename(project.title);
    if (label === "Save") {
      if (s.owner && !s.locked) void e.save();
      else e.tell(e.saved);
      return;
    }
    if (label === "Resize for all platforms") {
      e.display("All");
      return;
    }
    if (label === "100%") {
      const board = document.querySelector<HTMLElement>(".art");
      if (board) e.scale((dimensions[item.ratio][0] / board.clientWidth) * e.zoom);
      else e.tell("Open a visual to view actual pixels.");
      return;
    }
    if (label === "Duplicate" || label.startsWith("New")) {
      const uuid = crypto.randomUUID(),
        key = e.scope + ".file." + uuid;
      if (label === "Duplicate")
        localStorage.setItem(
          key,
          JSON.stringify({ ...project, title: project.title + " copy", updated: Date.now() }),
        );
      location.assign(
        "/studio?local=" +
          uuid +
          (label.includes(":") ? "&format=" + encodeURIComponent(label.split(":")[1]) : ""),
      );
      return;
    }
    open(label);
  }
  return (
    <main className="studio" data-theme={layout.theme}>
      <Dialogs e={e} />
      <header className="studio-top">
        <Link href={s.context ? "/calendar" : "/"} title="Return to workspace">
          <CodeXml />
          SyntaxAI
        </Link>
        <Menus e={e} action={action} />
        <div className="title">
          <button title="Rename" onClick={() => action("Rename")}>
            {project.title}
          </button>
          <small>
            <Check />
            {e.saved}
          </small>
        </div>
        <Toggles e={e} />
        <button className="boxed" onClick={() => action("Export")}>
          <Download />
          Export
        </button>
        <button className="primary" onClick={() => open("Schedule")}>
          <CalendarClock />
          Schedule
        </button>
      </header>
      {!focus && (
        <div className="formats">
          {formats.map((f, i) => {
            const Icon = icons[i];
            return (
              <button key={f} aria-pressed={mode === f} onClick={() => e.switchTo(f)}>
                <Icon />
                {f}
              </button>
            );
          })}
          <div className="spacer" />
          <button onClick={() => open("Approval status")}>{stateLabel(e)}</button>
          <button onClick={() => open("Comments")}>
            <MessageSquare />
            Comments
          </button>
          <button onClick={() => open("Context")}>
            <CodeXml />
            Context
          </button>
        </div>
      )}
      <div
        className="desk"
        style={{
          gridTemplateColumns:
            (left && viewport >= 860 ? layout.left + "px " : "") +
            "minmax(0,1fr)" +
            (right && viewport >= 1280 ? " " + layout.right + "px" : ""),
        }}
      >
        {left && (
          <aside className="conversation">
            <header>
              <h2>Conversation</h2>
              <button title="Hide conversation · Ctrl B" onClick={() => e.toggle("chat")}>
                <PanelLeftClose />
              </button>
            </header>
            <Conversation e={e} />
            <Split e={e} side="left" />
          </aside>
        )}
        <section className="center">
          {e.platform ? (
            <>
              <div className="strip spread">
                {e.platform} preview<button onClick={() => e.preview("")}>Close preview</button>
              </div>
              <div className="stage">
                {e.platform === "Instagram grid" ? (
                  <ProfileGrid e={e} />
                ) : (
                  <Feed e={e} n={e.platform as typeof item.network} />
                )}
              </div>
            </>
          ) : mode === "Text post" ? (
            <Writing e={e} />
          ) : mode === "Social post" ? (
            <>
              <NetworkSelect e={e} />
              <div className="stage">
                <Feed e={e} />
              </div>
              <VersionStrip e={e} />
            </>
          ) : (
            <>
              <div className="toolbar">
                <button
                  title="Undo · Ctrl Z"
                  disabled={e.versions[e.index].parent < 0}
                  onClick={() => e.go(e.versions[e.index].parent)}
                >
                  <Undo2 />
                </button>
                <button title="Redo · Ctrl Shift Z" disabled={e.redo < 0} onClick={() => e.go(e.redo)}>
                  <Redo2 />
                </button>
                <i />
                {["Select", "Pan", "Box", "Brush", "Comment"].map((v, i) => (
                  <button title={v} key={v} aria-pressed={e.tool === v} onClick={() => e.choose(v)}>
                    {i === 0 ? (
                      <MousePointer2 />
                    ) : i === 1 ? (
                      <Hand />
                    ) : i === 2 ? (
                      <SquareDashed />
                    ) : i === 3 ? (
                      <Brush />
                    ) : (
                      <MessageSquare />
                    )}
                  </button>
                ))}
                <select
                  className="view-select"
                  aria-label="Canvas view"
                  value={e.view}
                  onChange={(x) => e.display(x.target.value)}
                >
                  {["Single", "Together", "All", "Side by side", "Overlay", "Variants"].map((v) => (
                    <option
                      disabled={
                        v === "Variants"
                          ? !item.variants.length
                          : ["Side by side", "Overlay"].includes(v) && e.index === 0
                      }
                      key={v}
                    >
                      {v}
                    </option>
                  ))}
                </select>
                <div className="spacer" />
                <button title="Zoom out · −" onClick={() => e.scale(Math.max(0.1, e.zoom - 0.2))}>
                  <Minus />
                </button>
                <button onClick={() => e.scale(1)} title="Fit · Shift 1">
                  {e.zoom === 1 ? "Fit" : Math.round(e.zoom * 100) + "%"}
                </button>
                <button title="Zoom in · +" onClick={() => e.scale(Math.min(6, e.zoom + 0.2))}>
                  <Plus />
                </button>
                <button title="Fit · Shift 1" onClick={() => e.scale(1)}>
                  <Maximize />
                </button>
              </div>
              {e.movie ? (
                <VideoWorkspace e={e} />
              ) : mode === "Carousel" ? (
                <Slides e={e} />
              ) : (
                <>
                  <Artboards e={e} />
                  {!focus && <VersionStrip e={e} />}
                </>
              )}
            </>
          )}
        </section>
        {right && (
          <aside className="properties">
            <header>
              <h2>Properties</h2>
              <button title="Hide properties · Ctrl Shift P" onClick={() => e.toggle("properties")}>
                <PanelRightClose />
              </button>
            </header>
            <div className="scroll">
              {e.movie && <VideoProperties e={e} />}
              {["Carousel", "Social post", "Text post"].includes(mode) && <PublishingProperties e={e} />}
              {!["Social post", "Text post"].includes(mode) && <Properties e={e} />}
            </div>
            <Split e={e} side="right" />
          </aside>
        )}
      </div>
      <input
        aria-label="Upload references"
        type="file"
        accept="image/jpeg,image/png,image/webp,video/mp4,.pdf,.txt,.md"
        hidden
        ref={e.input}
        multiple
        onChange={(ev) => {
          e.attach([...(ev.target.files || [])]);
          ev.target.value = "";
        }}
      />
      {dialog === "Export" && <ExportDialog e={e} />}
      {dialog === "Version history" && (
        <Modal title={dialog} close={() => open("")}>
          {e.versions.map((v, i) => (
            <div className="row" key={i}>
              <small>
                v{i + 1}
                {v.parent >= 0 ? " ← v" + (v.parent + 1) : ""}
              </small>
              <input
                aria-label={"Version " + (i + 1)}
                value={v.name}
                onChange={(x) => e.renameVersion(i, x.target.value)}
              />
              <button
                onClick={() => {
                  e.go(i);
                  open("");
                }}
              >
                Restore
              </button>
            </div>
          ))}
        </Modal>
      )}
      {dialog === "Assets" && (
        <Modal title="Assets" close={() => open("")}>
          <button
            className="boxed"
            onClick={() => {
              open("");
              e.input.current?.click();
            }}
          >
            Upload files
          </button>
          {s.library.map((a) => (
            <div className="spread" key={a.id}>
              <span>{a.label}</span>
              <button
                disabled={item.refs.includes(a.id) || item.refs.length >= 8}
                onClick={() => {
                  e.commit({ refs: [...item.refs, a.id] }, "Attach asset");
                  open("");
                }}
              >
                Attach
              </button>
              {a.mime.startsWith("image") && (
                <button
                  onClick={() => {
                    change({ logo: a.id });
                    open("");
                  }}
                >
                  Logo
                </button>
              )}
              {/^(image|video)/.test(a.mime) && (
                <button
                  onClick={() => {
                    change({ photo: a.id });
                    open("");
                  }}
                >
                  Background
                </button>
              )}
            </div>
          ))}
        </Modal>
      )}
      {dialog === "Rename" && (
        <Modal title="Rename" close={() => open("")}>
          <form
            onSubmit={(ev) => {
              ev.preventDefault();
              if (title.trim()) {
                e.update({ title: title.trim() });
                open("");
              }
            }}
          >
            <input
              data-first
              aria-label="Project name"
              maxLength={90}
              value={title}
              onChange={(ev) => rename(ev.target.value)}
            />
            <button className="primary">Rename</button>
          </form>
        </Modal>
      )}
      {dialog === "Repurpose" && (
        <Modal title={dialog} close={() => open("")}>
          {formats.map((f) => (
            <button
              key={f}
              onClick={() => {
                e.switchTo(f, true);
                open("");
              }}
            >
              {f}
            </button>
          ))}
        </Modal>
      )}
      {(e.toast || s.error) && (
        <div className="notice" role="status">
          {s.error || e.toast}
          <button
            title="Dismiss"
            onClick={() => {
              s.report("");
              e.tell("");
            }}
          >
            <X />
          </button>
        </div>
      )}
    </main>
  );
}
function ProfileGrid({ e }: { e: Editor }) {
  const designs =
    e.mode === "Carousel"
      ? e.item.slides
      : [
          e.d,
          ...e.item.variants,
          ...e.versions
            .slice(0, e.index)
            .reverse()
            .map((v) => v.item.design),
        ];
  return (
    <div className="profile-grid">
      {designs.slice(0, 9).map((d, i) => (
        <Mini key={i} e={e} d={d} r="square" />
      ))}
    </div>
  );
}
