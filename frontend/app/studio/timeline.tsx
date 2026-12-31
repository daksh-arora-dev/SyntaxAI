import { useState, useEffect } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  Plus,
  Scissors,
  Trash2,
  Video,
  Type,
  Mic,
  Music,
  RefreshCw,
} from "lucide-react";
import { duration, sceneAt, sourceFrame, seek } from "./design";
import { type Editor, type Clip, unavailable } from "./editor";
import { Mini, Artboards } from "./canvas";

function useClips(e: Editor) {
  const clips = e.item.clips;
  const { i, start } = sceneAt(e.d, e.time);
  const clip = clips[i];
  function scrub(t: number) {
    e.play(false);
    e.seek(t);
  }
  function offset(n: number) {
    return clips.slice(0, n).reduce((t, c) => t + c.seconds, 0);
  }
  function set(next: Clip[], label: string, continuous = false) {
    const length = next.reduce((t, c) => t + c.seconds, 0);
    if (e.time >= length) e.seek(Math.max(0, length - 0.05));
    e.commit(
      {
        clips: next,
        cover: Math.min(e.item.cover, Math.max(0, length - 0.05)),
        design: { ...e.d, scenes: next },
      },
      label,
      continuous,
    );
  }
  function edit(p: Partial<Clip>) {
    set(
      clips.map((c, j) => (i === j ? { ...c, ...p } : c)),
      "Scene " + (i + 1) + " " + Object.keys(p)[0],
      true,
    );
  }
  function shift(step: number) {
    const next = clips.slice();
    next.splice(i + step, 0, ...next.splice(i, 1));
    set(next, "Reorder scene");
    scrub(next.slice(0, i + step).reduce((n, v) => n + v.seconds, 0));
  }
  function remove(j: number) {
    set(
      clips.filter((_, n) => n !== j),
      "Cut scene",
    );
    scrub(0);
  }
  function split() {
    const t = Math.round(e.time - start);
    const next = clips.slice();
    next.splice(
      i,
      1,
      { ...clip, seconds: t },
      { ...clip, offset: (clip.offset ?? 0) + t, seconds: clip.seconds - t },
    );
    set(next, "Split scene");
    scrub(start + t);
  }
  return { clips, clip, i, start, scrub, set, edit, shift, remove, split, offset };
}

export function VideoWorkspace({ e }: { e: Editor }) {
  const { d, s, time, playing, play } = e;
  const { clips, clip, i, start, scrub, set, split, offset } = useClips(e);
  const [story, board] = useState(false);
  const total = duration(d);
  const frame = sourceFrame(d, time, s.media);
  const video = frame.video;
  useEffect(() => {
    if (!playing) return;
    const base = performance.now() - time * 1000;
    let handle = 0;
    function update(now: number) {
      const next = (now - base) / 1000;
      if (next >= total) {
        scrub(0);
        return;
      }
      e.seek(next);
      handle = requestAnimationFrame(update);
    }
    handle = requestAnimationFrame(update);
    return () => cancelAnimationFrame(handle);
  }, [playing, total]);
  useEffect(() => {
    if (!video || s.busy) return;
    if (playing) {
      video.currentTime = frame.time % video.duration;
      video.loop = true;
      video.volume = (clip?.volume ?? 0) / 100;
      video.muted = !video.volume;
      void video.play().catch(() => s.report("Playback blocked. Press Play to resume."));
    } else void seek(video, frame.time).catch((err) => s.report(err.message));
    return () => video.pause();
  }, [playing, video, i, clip?.volume, s.busy, playing ? null : time]);
  useEffect(() => {
    if (s.busy) play(false);
  }, [s.busy]);
  const cut = Math.round(time - start);
  return (
    <>
      {story ? (
        <div className="stage">
          <div className="choices">
            {clips.map((c, n) => (
              <button
                key={n}
                onClick={() => {
                  scrub(offset(n));
                  board(false);
                }}
              >
                <Mini e={e} d={d} time={offset(n) + 0.4} />
                {n + 1}. {c.title.slice(0, 18)} · {c.seconds}s
              </button>
            ))}
          </div>
        </div>
      ) : (
        <Artboards e={e} />
      )}
      <div className="timeline">
        <div className="row">
          <button title={playing ? "Pause" : "Play"} onClick={() => play(!playing)}>
            {playing ? <Pause /> : <Play />}
          </button>
          <small>
            {time.toFixed(1)} / {total}s
          </small>
          <input
            aria-label="Playhead"
            type="range"
            min={0}
            max={total - 0.01}
            value={time}
            step={0.01}
            onChange={(x) => scrub(+x.target.value)}
          />
          <button
            title="Split at nearest second"
            disabled={!clip || cut < 1 || cut >= clip.seconds || clips.length >= 8}
            onClick={split}
          >
            <Scissors />
          </button>
          <button
            title="Add scene"
            disabled={clips.length >= 8}
            onClick={() => {
              set([...clips, { seconds: 3, title: "" }], "New scene");
              scrub(offset(clips.length));
            }}
          >
            <Plus />
          </button>
          <button disabled={!clips.length} aria-pressed={story} onClick={() => board(!story)}>
            Storyboard
          </button>
        </div>
        <div className="tracks">
          {["Clips", "Captions", "Voice", "Music"].map((v, j) => {
            const Icon = [Video, Type, Mic, Music][j];
            return (
              <div className="lane" key={v}>
                <small className="row">
                  <Icon />
                  {v}
                </small>
                {j === 3 ? (
                  <button disabled title={unavailable.audio}>
                    Music mixing unavailable
                  </button>
                ) : !clips.length ? (
                  <button disabled>No scenes</button>
                ) : (
                  clips.map((c, n) => (
                    <button
                      key={n}
                      style={{ flex: c.seconds + " 0 56px" }}
                      aria-pressed={n === i}
                      onClick={() => scrub(offset(n))}
                    >
                      {j === 0
                        ? "S" + (n + 1) + " · " + c.seconds + "s"
                        : j === 1
                          ? c.title || "No text"
                          : c.voice || "Add script"}
                    </button>
                  ))
                )}
              </div>
            );
          })}
        </div>
      </div>
    </>
  );
}
export function VideoProperties({ e }: { e: Editor }) {
  const { clips, clip, i, edit, shift, remove, offset, scrub } = useClips(e);
  const hook = clips
    .filter((_, n) => offset(n) < 3)
    .map((v) => v.title)
    .join(" ")
    .trim();
  return (
    <>
      <section className="stack">
        <div className="spread">
          <strong>{e.mode} cover</strong>
          <small>{e.item.cover.toFixed(1)}s</small>
        </div>
        <button className="boxed" onClick={() => e.commit({ cover: e.time }, "Pick cover")}>
          Use current frame
        </button>
        <button aria-pressed={e.layout.safe} onClick={() => e.arrange({ safe: !e.layout.safe })}>
          Safe zones
        </button>
        <small>
          First 3s ·{" "}
          {!hook ? "Add an opening line" : hook.split(/\s+/).length > 9 ? "Consider a shorter hook" : hook}
        </small>
      </section>
      {clip && (
        <section className="stack">
          <div className="spread">
            <strong>Scene {i + 1}</strong>
            <div className="row">
              <button title="Earlier" disabled={i === 0} onClick={() => shift(-1)}>
                <ChevronLeft />
              </button>
              <button title="Later" disabled={i === clips.length - 1} onClick={() => shift(1)}>
                <ChevronRight />
              </button>
              <button title="Delete scene" onClick={() => remove(i)}>
                <Trash2 />
              </button>
            </div>
          </div>
          <label>
            On-screen text
            <textarea value={clip.title} maxLength={160} onChange={(x) => edit({ title: x.target.value })} />
          </label>
          <label>
            Visual
            <select value={clip.photo || ""} onChange={(x) => edit({ photo: x.target.value || null })}>
              <option value="">Use background</option>
              {e.s.library
                .filter((a) => /^(image|video)/.test(a.mime))
                .map((a) => (
                  <option value={a.id} key={a.id}>
                    {a.label}
                  </option>
                ))}
            </select>
          </label>
          <div className="row">
            <label>
              Trim in (s)
              <input
                type="number"
                min={0}
                value={clip.offset || 0}
                onChange={(x) => edit({ offset: Math.max(+x.target.value, 0) })}
              />
            </label>
            <label>
              Length (s)
              <input
                type="number"
                min={1}
                max={15}
                value={clip.seconds}
                onChange={(x) => edit({ seconds: Math.round(Math.max(1, Math.min(+x.target.value, 15))) })}
              />
            </label>
          </div>
          <label>
            Transition
            <select value={clip.transition || "Cut"} onChange={(x) => edit({ transition: x.target.value })}>
              <option>Cut</option>
              <option>Fade</option>
            </select>
          </label>
          <label>
            Voiceover script
            <textarea value={clip.voice || ""} onChange={(x) => edit({ voice: x.target.value })} />
          </label>
          <label>
            Clip volume · preview only
            <input
              type="range"
              value={clip.volume || 0}
              onChange={(x) => edit({ volume: +x.target.value })}
            />
          </label>
          <small>Timeline exports are silent.</small>
          <button
            className="boxed"
            disabled={e.s.busy}
            onClick={() =>
              e.send(
                "Regenerate only scene " +
                  (i + 1) +
                  ". Replace its image and rewrite its title: " +
                  clip.title,
                false,
                true,
              )
            }
          >
            <RefreshCw />
            Regenerate scene
          </button>
        </section>
      )}
      <section className="stack">
        <strong>Scene transcript</strong>
        {clips.map((c, j) => (
          <div className="row" key={j}>
            <button onClick={() => scrub(offset(j))}>{offset(j)}s</button>
            <button className="line" onClick={() => scrub(offset(j))}>
              {c.voice || c.title || "Untitled"}
            </button>
            <button title="Cut line and clip" onClick={() => remove(j)}>
              <Trash2 />
            </button>
          </div>
        ))}
        <small>{unavailable.speech}</small>
      </section>
    </>
  );
}
