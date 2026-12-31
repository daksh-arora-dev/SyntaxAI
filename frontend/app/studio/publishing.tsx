import Markdown from "react-markdown";
import { useState, useRef } from "react";
import { type Editor, limits, platforms, type Network } from "./editor";
import { initial } from "./design";
import { Mini, Canvas } from "./canvas";
import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  ChevronLeft,
  ChevronRight,
  Copy,
  Heart,
  MessageCircle,
  Plus,
  Send,
  Trash2,
} from "lucide-react";

export function Slides({ e }: { e: Editor }) {
  const { slides, slide } = e.item;
  const choose = (slide: number) => {
    e.commit({ slide }, "Select slide");
    e.select(undefined);
  };
  const start = useRef(0);
  const [swipe, show] = useState(false);
  function move(step: number) {
    const next = slides.slice();
    next.splice(slide + step, 0, ...next.splice(slide, 1));
    e.commit({ slides: next, slide: slide + step }, "Reorder slides");
  }
  function add(copy: boolean) {
    const next = slides.slice();
    next.splice(
      slide + 1,
      0,
      copy ? { ...e.d } : { ...initial(""), background: e.d.background, ink: e.d.ink },
    );
    e.commit({ slides: next, slide: slide + 1 }, "Add slide");
  }
  return (
    <>
      <div className="strip row">
        <button aria-pressed={swipe} onClick={() => show(!swipe)}>
          Swipe preview
        </button>
        <button title="Previous" disabled={!slide} onClick={() => choose(slide - 1)}>
          <ChevronLeft />
        </button>
        <small>
          {slide + 1} / {slides.length}
        </small>
        <button title="Next" disabled={slide === slides.length - 1} onClick={() => choose(slide + 1)}>
          <ChevronRight />
        </button>
        <div className="spacer" />
        <button title="Move left" disabled={!slide} onClick={() => move(-1)}>
          <ArrowLeft />
        </button>
        <button title="Move right" disabled={slide === slides.length - 1} onClick={() => move(1)}>
          <ArrowRight />
        </button>
        <button title="Duplicate slide" onClick={() => add(true)}>
          <Copy />
        </button>
        <button
          title="Delete slide"
          disabled={slides.length === 1}
          onClick={() =>
            e.commit(
              { slides: slides.filter((_, i) => i !== slide), slide: Math.max(0, slide - 1) },
              "Delete slide",
            )
          }
        >
          <Trash2 />
        </button>
        <button title="Add slide" onClick={() => add(false)}>
          <Plus />
          Slide
        </button>
      </div>
      <div
        className="stage slides"
        onPointerDown={(x) => (start.current = x.clientX)}
        onPointerUp={(x) => {
          if (!swipe || Math.abs(x.clientX - start.current) < 42) return;
          choose(Math.min(slides.length - 1, Math.max(0, slide + (x.clientX > start.current ? -1 : 1))));
        }}
      >
        {swipe ? (
          <div className="swipe">
            <Mini e={e} d={e.d} />
          </div>
        ) : (
          <div className="slide-line">
            {slides.map((d, i) =>
              i === slide ? (
                <Canvas
                  key={i}
                  e={e}
                  d={d}
                  r={e.item.ratio}
                  width={Math.min(360, window.innerHeight * 0.29) * e.zoom}
                  label={"Slide " + (i + 1)}
                />
              ) : (
                <button
                  className="other-slide"
                  style={{ width: Math.min(360, window.innerHeight * 0.29) * e.zoom }}
                  onClick={() => choose(i)}
                  key={i}
                >
                  <Mini e={e} d={d} />
                  {i + 1}
                </button>
              ),
            )}
          </div>
        )}
      </div>
      <div className="version-strip">
        <small>Slides</small>
        {slides.map((v, i) => (
          <button key={i} aria-pressed={slide === i} onClick={() => choose(i)}>
            <Mini e={e} d={v} />
            {i + 1}
          </button>
        ))}
      </div>
    </>
  );
}
export function NetworkSelect({ e }: { e: Editor }) {
  return (
    <div className="strip row">
      {platforms.map((n) => (
        <button
          key={n}
          aria-pressed={n === e.item.network}
          onClick={() => e.commit({ network: n }, "Switch preview")}
        >
          {n}
        </button>
      ))}
    </div>
  );
}
export function caption(e: Editor, n = e.item.network) {
  const { item } = e;
  if (e.mode === "Text post")
    return item.writing
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/_(.+?)_/g, "$1")
      .replace(/^#{1,4} /gm, "");
  return [item.captions[n] ?? e.d.caption, item.tags, item.mentions, item.link].filter(Boolean).join("\n");
}
export function Feed({ e, n = e.item.network }: { e: Editor; n?: Network }) {
  const [all, toggle] = useState(false);
  const value = caption(e, n),
    cut = { Instagram: 125, LinkedIn: 210, X: 280, YouTube: 160 }[n];
  const text = (
    <div className="feed-text">
      <p>
        {all ? value : value.slice(0, cut)}
        {value.length > cut && !all && "…"}
      </p>
      {value.length > cut && <button onClick={() => toggle(!all)}>{all ? "Show less" : "Show more"}</button>}
    </div>
  );
  const name = e.s.context?.business.name || e.project.title;
  return (
    <article className={"feed " + n}>
      <header>
        <span>{name.charAt(0).toUpperCase()}</span>
        <strong>{name}</strong>
        <small>{n}</small>
      </header>
      {n !== "Instagram" && text}
      {e.mode !== "Text post" && (
        <div className="feed-media">
          <Mini e={e} d={e.d} time={e.item.cover} />
        </div>
      )}
      <div className="row reactions" aria-hidden>
        <Heart />
        <MessageCircle />
        <Send />
        <div className="spacer" />
        <Bookmark />
      </div>
      {n === "Instagram" && text}
      {e.item.first && <p className="first-comment">{e.item.first}</p>}
    </article>
  );
}
export function PublishingProperties({ e }: { e: Editor }) {
  const { item, commit, d } = e,
    n = item.network;
  const count = Array.from(caption(e)).length;
  if (e.mode === "Carousel") {
    const base = item.slides[0];
    return (
      <section className="stack">
        <strong>
          Slide {item.slide + 1} of {item.slides.length}
        </strong>
        <button className="boxed" onClick={() => e.request("Edit all slides: ")}>
          Ask about all slides
        </button>
        {(["size", "background", "ink", "align"] as const).map((key) => (
          <div key={key} className="spread">
            {key}
            <small>{item.slides.every((v) => v[key] === base[key]) ? "Consistent" : "Varies"}</small>
          </div>
        ))}
        <small>
          Margins ·{" "}
          {item.slides.some((v) => Object.keys(v.positions).length) ? "Custom positions" : "Default"}
        </small>
        <button
          className="boxed"
          onClick={() =>
            commit(
              {
                slides: item.slides.map((v) => ({
                  ...v,
                  background: d.background,
                  accent: d.accent,
                  ink: d.ink,
                  align: d.align,
                  size: d.size,
                  positions: d.positions,
                })),
              },
              "Match style",
            )
          }
        >
          Match style across slides
        </button>
      </section>
    );
  }
  return (
    <section className="stack">
      <strong>{n} copy</strong>
      <small>
        {count.toLocaleString()} / {limits[n]} {count > limits[n] ? "· Over limit" : ""}
      </small>
      {e.mode === "Text post" ? (
        <>
          <strong>Opening lines</strong>
          {item.heading.map((v, i) => (
            <button
              className="example"
              key={i}
              onClick={() =>
                commit({ writing: [v, ...item.writing.split("\n").slice(1)].join("\n") }, "Switch opening")
              }
            >
              {v}
            </button>
          ))}
          <button
            className="boxed"
            disabled={!item.writing}
            onClick={() =>
              commit(
                { heading: [...new Set([...item.heading, item.writing.split("\n")[0]])] },
                "Save opening",
              )
            }
          >
            Keep first line
          </button>
          <button
            onClick={() => e.request("Write a different opening for this post. Keep the rest unchanged.")}
          >
            Ask for another opening
          </button>
        </>
      ) : (
        <>
          <label>
            Shared caption
            <textarea rows={4} value={d.caption} onChange={(x) => e.change({ caption: x.target.value })} />
          </label>
          <label>
            {n} override
            <textarea
              rows={4}
              placeholder="Uses shared caption"
              value={item.captions[n] ?? ""}
              onChange={(x) =>
                commit(
                  { captions: { ...item.captions, [n]: x.target.value || undefined } },
                  "Edit " + n,
                  true,
                )
              }
            />
          </label>
          {(["tags", "mentions", "first", "link", "alt"] as const).map((k, i) => (
            <label key={k}>
              {["Hashtags", "Mentions", "First comment", "Link", "Alt text"][i]}
              <input value={item[k]} onChange={(x) => commit({ [k]: x.target.value }, k, true)} />
            </label>
          ))}
          <button onClick={() => e.open("Assets")} className="boxed">
            Select post media
          </button>
        </>
      )}
      <button className="boxed" onClick={() => e.copy(caption(e))}>
        Copy plain text
      </button>
    </section>
  );
}
export function Writing({ e }: { e: Editor }) {
  const { item } = e;
  const [preview, show] = useState(false);
  const [rich, toggle] = useState(false);
  const writing = useRef<HTMLTextAreaElement>(null);
  function wrap(marker: string) {
    const el = writing.current;
    if (!el) return;
    const a = el.selectionStart,
      b = el.selectionEnd;
    const content = item.writing.slice(a, b);
    e.commit(
      { writing: item.writing.slice(0, a) + marker + content + marker + item.writing.slice(b) },
      "Format passage",
    );
    requestAnimationFrame(() => {
      el.focus();
      el.setSelectionRange(a + marker.length, b + marker.length);
    });
  }
  const [passage, select] = useState("");
  const words = item.writing.match(/\S+/g)?.length || 0;
  return (
    <>
      <NetworkSelect e={e} />
      {preview ? (
        <div className="stage">
          <Feed e={e} />
        </div>
      ) : (
        <div className="writing">
          <div className="tools-row">
            <button title="Bold in Markdown" disabled={rich} onClick={() => wrap("**")}>
              <b>B</b>
            </button>
            <button title="Italic in Markdown" disabled={rich} onClick={() => wrap("_")}>
              <em>I</em>
            </button>
            <button aria-pressed={rich} onClick={() => toggle(!rich)}>
              Markdown preview
            </button>
            {["Rewrite", "Shorten", "Expand", "Change tone"].map((v) => (
              <button
                key={v}
                disabled={!passage && !item.writing}
                onClick={() =>
                  e.request(
                    v +
                      " this passage. Return the complete post preserving the rest.\n" +
                      (passage || item.writing),
                  )
                }
              >
                {v}
              </button>
            ))}
          </div>
          {rich ? (
            <div className="scroll rich-text">
              <Markdown skipHtml>{item.writing}</Markdown>
            </div>
          ) : (
            <textarea
              ref={writing}
              aria-label="Post text"
              spellCheck
              placeholder="Write the first line…"
              value={item.writing}
              onChange={(x) => e.commit({ writing: x.target.value }, "Write", true)}
              onSelect={(x) =>
                select(item.writing.slice(x.currentTarget.selectionStart, x.currentTarget.selectionEnd))
              }
            />
          )}
        </div>
      )}
      <div className="strip spread">
        <small>
          {words} words · {Array.from(item.writing).length} characters · {Math.ceil(words / 220)} min read
        </small>
        <button onClick={() => show(!preview)}>{preview ? "Edit post" : "Feed preview"}</button>
      </div>
    </>
  );
}
