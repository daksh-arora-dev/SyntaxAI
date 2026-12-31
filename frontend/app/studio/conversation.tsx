import { memo, useEffect, useMemo, useRef, useState } from "react";
import Markdown from "react-markdown";
import gfm from "remark-gfm";
import {
  ArrowUp,
  Bookmark,
  Check,
  Clock3,
  Copy,
  FileText,
  History,
  Maximize2,
  Paperclip,
  Pencil,
  RefreshCw,
  Square,
  X,
  ArrowUpRight,
  Images,
  Type,
  Film,
  Plus,
  LoaderCircle,
} from "lucide-react";
import { type Editor, examples, formats, names, read, type Format } from "./editor";
import { ratios, type Version } from "./design";
import { Modal } from "./panels";

function Activity({ phase }: { phase: string }) {
  const [steps, record] = useState<{ label: string; at: number; end?: number }[]>([]);
  const [now, tick] = useState(Date.now());
  useEffect(() => {
    const t = Date.now();
    record((prev) => {
      const rows = prev.map((v) => (v.end ? v : { ...v, end: t }));
      if (!phase) return rows;
      return [...(prev.at(-1)?.end ? [] : rows), { label: phase, at: t }];
    });
    if (phase) {
      const id = setInterval(() => tick(Date.now()), 500);
      return () => clearInterval(id);
    }
  }, [phase]);
  if (!steps.length) return null;
  return (
    <details className="activity" open={!!phase}>
      <summary>{phase || "Last activity · " + steps.length + " steps"}</summary>
      {steps.map((step, i) => (
        <div className="row" key={i}>
          {step.end ? <Check /> : <LoaderCircle className="spinner" />}
          <div>
            <strong>
              {/brand/i.test(step.label)
                ? "Brand context"
                : /layout/i.test(step.label)
                  ? "Copy and layout"
                  : /artwork/i.test(step.label)
                    ? "Artwork"
                    : /Encod/i.test(step.label)
                      ? "Video"
                      : "Studio"}
            </strong>
            <small>{step.label}</small>
          </div>
          <small>{Math.max(0, ((step.end || now) - step.at) / 1000).toFixed(1)}s</small>
        </div>
      ))}
    </details>
  );
}
const Message = memo(function Message({ text }: { text: string }) {
  return <Markdown skipHtml remarkPlugins={[gfm]}>{text}</Markdown>;
});

function promptText(v: Version) {
  const instruction = v.instruction || "";
  if (!instruction.startsWith("Use the complete attached")) return instruction;
  // The recorded request already contains the ordered text of each brief part.
  const request = v.records.find(r => r.type === "chat")?.request;
  const messages = request?.messages as { content: string }[] | undefined;
  if (!messages?.[1]) return instruction;
  try {
    const data = JSON.parse(messages[1].content) as { references: {label: string; text?: string}[] };
    return data.references.filter(ref => /^Brief \d+ of \d+\.txt$/.test(ref.label))
      .map(ref => ref.text).join("") || instruction;
  } catch {
    return instruction;
  }
}

function Turn({ e, v }: { e: Editor; v: Version }) {
  const { s } = e;
  const prompt = useMemo(() => promptText(v), [v]);
  return (
    <div className="turn">
      {prompt && (
        <>
          <div className="spread">
            <strong>You</strong>
            <div className="row">
              <button
                title="Edit and rerun"
                onClick={() => {
                  s.write(prompt);
                  e.open("Full brief");
                }}
              >
                <Pencil />
              </button>
              <button title="Copy prompt" onClick={() => e.copy(prompt)}>
                <Copy />
              </button>
            </div>
          </div>
          <div className="message">
            <Message text={prompt} />
          </div>
        </>
      )}
      <div className="spread">
        <strong>SyntaxAI</strong>
        <div className="row">
          <button title="Copy response" onClick={() => e.copy(v.reply || "")}>
            <Copy />
          </button>
          <button
            title="Insert output"
            onClick={() =>
              e.mode === "Carousel"
                ? e.change(v.design, "Insert slide", false)
                : e.commit(
                    {
                      design: { ...v.design, kind: e.d.kind },
                      writing: v.design.caption,
                      clips: v.design.scenes,
                    },
                    "Insert output",
                  )
            }
          >
            <Plus />
          </button>
          <button
            disabled={s.busy}
            title="Regenerate"
            onClick={() => e.send(prompt || "Regenerate this direction", false, true)}
          >
            <RefreshCw />
          </button>
        </div>
      </div>
      <div className="message">
        <Message text={v.reply || ""} />
      </div>
      {v.suggestion && (
        <button className="example" onClick={() => s.write(v.suggestion!)}>
          {v.suggestion}
          <ArrowUpRight />
        </button>
      )}
    </div>
  );
}
export function Conversation({ e }: { e: Editor }) {
  const { s, item, dialog, open } = e;
  const [saved, save] = useState<string[]>(() => read(e.scope + ".prompts", []));
  const [drag, over] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null),
    body = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = field.current;
    if (el) {
      el.style.height = "auto";
      el.style.height = Math.min(window.innerHeight * 0.4, el.scrollHeight + 3) + "px";
    }
  }, [s.prompt, dialog]);
  useEffect(() => {
    if (body.current) body.current.scrollTop = body.current.scrollHeight;
  }, [s.index, e.sent, e.question]);
  const hint = s.prompt.match(/(?:^|\s)([@/])([^\s@/]*)$/);
  const entries =
    hint?.[1] === "/"
      ? ["resize", "variants", "caption", "rewrite", "shorten", "expand"]
      : [
          ...e.versions.map((_, i) => "v" + (i + 1)),
          ...item.slides.map((_, i) => "slide" + (i + 1)),
          ...item.clips.map((_, i) => "scene" + (i + 1)),
          "selection",
          ...s.library.map((v) => v.label),
        ];
  function choose(v: string) {
    const asset = s.library.find((a) => a.label === v);
    if (asset && !item.refs.includes(asset.id) && item.refs.length < 8)
      e.commit(
        { refs: [...item.refs, asset.id], roles: { ...item.roles, [asset.id]: "Style reference" } },
        "Mention reference",
      );
    s.write(
      s.prompt.slice(0, -hint![2].length - 1) +
        (hint![1] === "/"
          ? (v === "resize"
              ? "Resize the design for " + names[item.ratio]
              : v === "caption"
                ? "Write a caption for this design"
                : v === "variants"
                  ? "Create two directions"
                  : v + " this copy") + ": "
          : "@" + v + " "),
    );
    if (v === "variants") e.count(2);
    field.current?.focus();
  }
  function editor(full: boolean) {
    return (
      <textarea
        className={full ? "brief-long" : ""}
        ref={full || dialog !== "Full brief" ? field : null}
        data-first
        aria-label={full ? "Full brief" : "Describe a change"}
        placeholder="Describe what you want to create…"
        rows={full ? 20 : 4}
        value={s.prompt}
        onChange={(x) => s.write(x.target.value)}
        maxLength={40000}
        onPaste={(x) => {
          const files = Array.from(x.clipboardData.files);
          if (files.length) {
            x.preventDefault();
            e.attach(files);
          }
        }}
        onKeyDown={(x) => {
          if (x.key === "Enter" && (x.ctrlKey || x.metaKey)) {
            x.preventDefault();
            void e.send();
          }
        }}
      />
    );
  }
  const send = s.busy ? (
    <button title="Stop waiting" disabled={!e.sent} onClick={s.stop}>
      <Square />
    </button>
  ) : (
    <button
      className="send"
      aria-label="Send"
      title="Send · Ctrl Enter"
      disabled={!s.prompt.trim() || s.locked}
      onClick={() => e.send()}
    >
      <ArrowUp />
    </button>
  );
  const chars = <small>{s.prompt.length.toLocaleString("en-US")} / 40,000</small>;
  const turns = s.chain.filter((v) => v.reply);
  return (
    <div
      className={"chat-body" + (drag ? " dragging" : "")}
      onDragOver={(x) => {
        x.preventDefault();
        over(true);
      }}
      onDragLeave={(x) => {
        if (!x.currentTarget.contains(x.relatedTarget as Node)) over(false);
      }}
      onDrop={(x) => {
        x.preventDefault();
        over(false);
        if (x.dataTransfer.files.length) e.attach([...x.dataTransfer.files]);
        else s.write(s.prompt + x.dataTransfer.getData("text/plain"));
      }}
    >
      <div className="messages scroll" ref={body}>
        {s.job && !turns.length && (
          <div className="stack">
            <strong>Post brief</strong>
            <p>{s.job.input.brief}</p>
            <p>{s.job.result?.visual_brief}</p>
            <p>{s.job.reason}</p>
          </div>
        )}
        {!s.job && !e.sent && (
          <>
            <h3>Start with a brief</h3>
            {examples.map((v, i) => {
              const Icon = [Images, Type, Film][i];
              return (
                <button
                  className="example"
                  key={v}
                  onClick={() => {
                    e.switchTo((["Image", "Carousel", "Reel"] as const)[i]);
                    s.write(v);
                    field.current?.focus();
                  }}
                >
                  <Icon />
                  <span>
                    <strong>{["Product photography", "Launch carousel", "Short-form video"][i]}</strong>
                    {v}
                  </span>
                  <ArrowUpRight />
                </button>
              );
            })}
          </>
        )}
        {turns.map((v, i) => (
          <Turn key={i} e={e} v={v} />
        ))}
        {e.sent && <p className="message">{e.sent}</p>}
        <Activity phase={s.phase} />
        {e.question && <p>{e.question}</p>}
        {s.error && (
          <div className="failure">
            {s.error}
            <button onClick={() => e.send()}>Retry brief</button>
          </div>
        )}
      </div>
      <section className="compose">
        {item.refs.length > 0 && (
          <div className="attachments">
            {item.refs.map((id) => {
              const asset = s.library.find((a) => a.id === id),
                el = s.media[id];
              return (
                <div key={id} className="row">
                  {el instanceof HTMLImageElement ? (
                    <img alt="" src={el.src} />
                  ) : el instanceof HTMLVideoElement ? (
                    <video src={el.src} muted />
                  ) : (
                    <FileText />
                  )}
                  <span title={asset?.label}>{asset?.label || "Reference"}</span>
                  <select
                    aria-label="Attachment role"
                    value={item.roles[id] || "Style reference"}
                    onChange={(ev) => {
                      e.commit({ roles: { ...item.roles, [id]: ev.target.value } }, "Change file role");
                      if (ev.target.value === "Logo" && asset?.mime.startsWith("image/"))
                        e.change({ logo: id, photo: e.d.photo === id ? null : e.d.photo }, "Set logo", false);
                    }}
                  >
                    {["Product", "Style reference", "Logo", "Source text"].map((v) => (
                      <option key={v}>{v}</option>
                    ))}
                  </select>
                  <button
                    title="Detach"
                    onClick={() => e.commit({ refs: item.refs.filter((k) => k !== id) }, "Detach reference")}
                  >
                    <X />
                  </button>
                </div>
              );
            })}
          </div>
        )}
        <div className="brief">
          {editor(false)}
          {hint && (
            <div className="hints">
              {entries
                .filter((v) => v.toLowerCase().startsWith(hint[2].toLowerCase()))
                .slice(0, 7)
                .map((v, i) => (
                  <button key={i} onClick={() => choose(v)}>
                    {hint[1]}
                    {v}
                  </button>
                ))}
            </div>
          )}
          <div className="row">
            {chars}
            <div className="spacer" />
            <button title="Saved prompts and history" onClick={() => open("Prompt history")}>
              <History />
            </button>
            <button
              title="Save prompt"
              disabled={!s.prompt.trim()}
              onClick={() => {
                const list = [...new Set([s.prompt, ...saved])];
                save(list);
                localStorage.setItem(e.scope + ".prompts", JSON.stringify(list));
                e.tell("Prompt saved");
              }}
            >
              <Bookmark />
            </button>
            <button title="Expand brief" onClick={() => open("Full brief")}>
              <Maximize2 />
            </button>
          </div>
        </div>
        <div className="row controls">
          <button title="Attach files" onClick={() => e.input.current?.click()}>
            <Paperclip />
          </button>
          <select aria-label="Format" value={e.mode} onChange={(x) => e.switchTo(x.target.value as Format)}>
            {formats.map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
          <select
            aria-label="Ratio"
            value={item.ratio}
            onChange={(x) => e.commit({ ratio: x.target.value as typeof item.ratio }, "Resize")}
          >
            {ratios.map((v) => (
              <option value={v} key={v}>
                {names[v]}
              </option>
            ))}
          </select>
          <select
            aria-label="Variants"
            title="Number of variants"
            value={e.variants}
            onChange={(x) => e.count(+x.target.value)}
          >
            {[1, 2, 3, 4].map((n) => (
              <option value={n} key={n}>
                {n}×
              </option>
            ))}
          </select>
          <div className="spacer" />
          {send}
        </div>
      </section>
      {dialog === "Full brief" && (
        <Modal title="Full brief" close={() => open("")} wide>
          {editor(true)}
          <div className="spread">
            {chars}
            <span>Ctrl / ⌘ + Enter to send</span>
            {send}
          </div>
        </Modal>
      )}
      {dialog === "Review plan" && (
        <Modal title={dialog} close={() => open("")}>
          <p>Edit the instructions before generating {e.planCount} output(s).</p>
          <textarea rows={7} aria-label="Plan" value={e.plan} onChange={(x) => e.planEdit(x.target.value)} />
          <button className="primary" onClick={() => e.send(s.prompt, true)}>
            Approve plan and generate
          </button>
        </Modal>
      )}
      {dialog === "Prompt history" && (
        <Modal title={dialog} close={() => open("")}>
          {[
            ["Saved prompts", saved],
            ["Recent prompts", read<string[]>(e.scope + ".history", [])],
          ].map(([label, list]) => (
            <section key={String(label)}>
              <h3>{label}</h3>
              {!list.length && <small>Nothing here yet.</small>}
              {(list as string[]).map((v, i) => (
                <button
                  key={i}
                  className="example"
                  onClick={() => {
                    s.write(v);
                    open("");
                  }}
                >
                  {v.slice(0, 120)}
                </button>
              ))}
            </section>
          ))}
        </Modal>
      )}
    </div>
  );
}
