import { useState, useEffect } from "react";
import { Check, Copy, Search, Trash2, File, Clock, CalendarDays, MapPin } from "lucide-react";
import { type Editor, type Network, read, platforms, limits, examples, unavailable } from "./editor";
import { Modal } from "./panels";
import { Mini } from "./canvas";
import { Feed, caption } from "./publishing";
import { Generator } from "@/components/generator";

function Context({ e }: { e: Editor }) {
  const [search, query] = useState(""),
    [tab, set] = useState("All");
  const { s } = e;
  const records = s.records;
  const sections: { name: string; body: unknown; group: string }[] = [];
  function add(group: string, name: string, body: unknown) {
    sections.push({ group, name, body });
  }
  records.forEach((r, i) => {
    const group = r.type === "image" ? "Artwork" : "Chat";
    add(group, "Request " + (i + 1), r.request);
    const messages = r.request.messages as { role: string; content: string }[];
    if (messages) {
      for (const m of messages) {
        if (m.role === "system") add(group, "System prompt", m.content);
        else
          try {
            for (const [key, v] of Object.entries(JSON.parse(m.content))) add(group, key, v);
          } catch {
            add(group, m.role, m.content);
          }
      }
    }
    if (r.response) add(group, "Response", r.response);
  });
  add("Video", "Browser render settings", {
    fps: 24,
    codec: "avc",
    audio: false,
    design: e.d,
    ratio: e.item.ratio,
    scenes: e.item.clips,
    cover: e.item.cover,
  });
  add("Project", "Post details", s.project.post);
  add("Project", "Current brand", s.profile);
  add("Project", "Current work (includes unsent edits)", e.item);
  add("Project", "Unsent brief", s.prompt);
  add("Project", "Conversation", s.project.conversation);
  const filtered = sections.filter(
    (x) =>
      (tab === "All" || x.group === tab) && JSON.stringify(x).toLowerCase().includes(search.toLowerCase()),
  );
  return (
    <Modal title="Context" close={() => e.open("")} wide>
      <div className="tools-row">
        {["All", "Chat", "Artwork", "Video", "Project"].map((x) => (
          <button key={x} aria-pressed={tab === x} onClick={() => set(x)}>
            {x}
          </button>
        ))}
      </div>
      <input
        data-first
        type="search"
        placeholder="Search prompts, settings and messages"
        value={search}
        onChange={(x) => query(x.target.value)}
      />
      <small>
        Recorded requests on this branch. Binary inputs use file IDs and hashes. Video uses the local
        renderer, with no external video model.
      </small>
      <div className="row">
        <button className="boxed" onClick={() => e.copy(JSON.stringify(sections, null, 2))}>
          <Copy />
          Copy all
        </button>
        {records.some((r) => r.type === "image") && (
          <button
            onClick={() =>
              s
                .copyWithFiles()
                .then(() => e.tell("Copied request data and files"))
                .catch(() => e.tell("Clipboard blocked"))
            }
          >
            Copy requests with files
          </button>
        )}
      </div>
      {!filtered.length && <small>No matching requests recorded.</small>}
      {filtered.map((entry, i) => (
        <section key={entry.group + entry.name + i}>
          <div className="spread">
            <strong>
              {entry.group} · {entry.name}
            </strong>
            <button
              onClick={() =>
                e.copy(typeof entry.body === "string" ? entry.body : JSON.stringify(entry.body, null, 2))
              }
            >
              Copy
            </button>
          </div>
          <pre>{typeof entry.body === "string" ? entry.body : JSON.stringify(entry.body, null, 2)}</pre>
        </section>
      ))}
    </Modal>
  );
}
function Comments({ e }: { e: Editor }) {
  const [text, write] = useState("");
  const { comments, slide } = e.item;
  return (
    <Modal title="Comments" close={() => e.open("")}>
      <p>Local to this browser. Choose the comment tool and click an artboard to pin a note.</p>
      <div className="row">
        <MapPin />
        {e.movie ? e.time.toFixed(1) + "s" : "Slide " + (slide + 1)} · {Math.round(e.point.x * 100)}%,{" "}
        {Math.round(e.point.y * 100)}%
      </div>
      <textarea data-first placeholder="Leave a note" value={text} onChange={(x) => write(x.target.value)} />
      <button
        className="primary"
        disabled={!text.trim() || e.s.locked}
        onClick={() => {
          e.commit(
            { comments: [...comments, { ...e.point, text, time: e.time, slide, resolved: false }] },
            "Pin note",
          );
          e.open("");
          e.choose("Select");
        }}
      >
        Pin comment
      </button>
      {comments.map((c, i) => (
        <section key={i}>
          <p>
            {i + 1}. {c.text}
          </p>
          <div className="row">
            <button
              onClick={() => {
                e.seek(c.time);
                e.commit({ slide: c.slide }, "Show note");
                e.open("");
              }}
            >
              Go to {e.movie ? c.time.toFixed(1) + "s" : "slide " + (c.slide + 1)}
            </button>
            <button
              onClick={() =>
                e.commit(
                  { comments: comments.map((v, j) => (i === j ? { ...v, resolved: !v.resolved } : v)) },
                  "Resolve comment",
                )
              }
            >
              {c.resolved ? "Reopen" : "Resolve"}
            </button>
          </div>
        </section>
      ))}
    </Modal>
  );
}
const localZone = Intl.DateTimeFormat().resolvedOptions().timeZone;
function wall(t: number, zone: string) {
  const format = new Intl.DateTimeFormat("sv-SE", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  return format.format(t).replace(" ", "T");
}
function instant(when: string, zone: string) {
  if (!when) return "";
  const target = Date.parse(when + "Z");
  let utc = target;
  if (!Number.isFinite(target)) return "";
  for (let i = 0; i < 3; i++) utc += target - Date.parse(wall(utc, zone) + "Z");
  return wall(utc, zone) === when ? new Date(utc).toISOString() : "";
}
export function stateLabel(e: Editor) {
  const job = e.s.job;
  if (!job) return e.item.status;
  if (job.status === "approved")
    return job.scheduled_at && Date.parse(job.scheduled_at) > Date.now() ? "Scheduled" : "Approved";
  return (
    (
      {
        review: "In review",
        ready: "In review",
        sent: "Published",
        blocked: "Changes requested",
        escalated: "Changes requested",
        failed: "Failed",
      } as Record<string, string>
    )[job.status] || job.status
  );
}
function Schedule({ e }: { e: Editor }) {
  const { item, s } = e;
  const [zone, pick] = useState(item.schedule?.zone || localZone);
  const [when, set] = useState(item.schedule?.when || s.when || wall(Date.now() + 3600000, localZone));
  const [targets, select] = useState<Network[]>(item.schedule?.targets || [item.network]);
  const [instagram, deliver] = useState(false);
  const [problem, fail] = useState("");
  const iso = instant(when, zone),
    publish = caption(e, "Instagram");
  const validDate = !!iso && Date.parse(iso) > Date.now();
  const supported =
    targets.length === 1 && targets[0] === "Instagram" && e.mode !== "Text post" && e.mode !== "Carousel";
  const disabled =
    s.busy || s.locked || !s.owner || !s.profile || !publish.trim() || publish.length > 2200 || !supported;
  async function approve() {
    fail("");
    if (!iso || !validDate) return fail("Choose a future time in this zone.");
    try {
      await s.submit(
        "approve",
        { design: { ...e.d, caption: publish }, refs: item.refs },
        "",
        e.versions[e.index].server ?? s.index,
        item.ratio,
        instagram,
        false,
        s.job,
        iso,
      );
    } catch (err) {
      fail(err instanceof Error ? err.message : "Could not approve the post.");
    }
  }
  return (
    <Modal title="Schedule" close={() => e.open("")} wide>
      <div className="schedule-grid">
        <div className="stack">
          <div className="spread">
            <strong>{stateLabel(e)}</strong>
            <small>{e.mode}</small>
          </div>
          <label>
            Date and time
            <input type="datetime-local" value={when} onChange={(x) => set(x.target.value)} />
          </label>
          <label>
            Time zone
            <select value={zone} onChange={(x) => pick(x.target.value)}>
              {[...new Set([localZone, "UTC", ...Intl.supportedValuesOf("timeZone")])].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <div className="tools-row">
            {platforms.map((n) => (
              <button
                key={n}
                aria-pressed={targets.includes(n)}
                onClick={() => {
                  deliver(false);
                  select(targets.includes(n) ? targets.filter((v) => v !== n) : [...targets, n]);
                }}
              >
                {n}
              </button>
            ))}
          </div>
          {!validDate && <small>Choose a valid future date and time.</small>}
          {targets.map((n) => (
            <small key={n}>
              {n} · {Array.from(caption(e, n)).length} / {limits[n]}
            </small>
          ))}
          <button
            className="boxed"
            disabled={!targets.length || !validDate || s.locked}
            onClick={() => {
              e.commit({ schedule: { zone, when, targets } }, "Plan date");
              e.tell("Saved locally. Nothing will be published.");
              e.open("");
            }}
          >
            Save local plan
          </button>
          <small>
            Local plans stay on this device.{" "}
            {supported
              ? "Calendar approval saves a single rendered post."
              : unavailable.publishing + " Multi-slide and text-only delivery are unavailable."}
          </small>
          {supported && (
            <label className="row">
              <input type="checkbox" checked={instagram} onChange={(x) => deliver(x.target.checked)} />
              Send through connected Instagram account
            </label>
          )}
          {!publish.trim() && <small>Add a caption to approve.</small>}
          {!s.owner && <small>Sign in as the owner for calendar approval.</small>}
          {s.owner && !s.profile && <small>A business profile is required for approval.</small>}
          <button className="primary" disabled={disabled || !validDate} onClick={approve}>
            {s.busy ? s.phase : instagram ? "Approve Instagram delivery" : "Approve and return to calendar"}
          </button>
          {problem && <p role="alert">{problem}</p>}
        </div>
        <div className="stack">
          {targets.map((n) => (
            <Feed key={n} n={n} e={e} />
          ))}
        </div>
      </div>
    </Modal>
  );
}
function luminance(color: string) {
  return [1, 3, 5].reduce((n, i, j) => {
    const v = parseInt(color.slice(i, i + 2), 16) / 255;
    return n + [0.2126, 0.7152, 0.0722][j] * (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
  }, 0);
}
function Review({ e }: { e: Editor }) {
  const { s, d, item, dialog, commit } = e;
  const a = luminance(d.ink),
    b = luminance(d.background);
  const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  const text = [d.headline, d.detail, d.cta, caption(e), ...item.clips.map((v) => v.title)].join("\n");
  const flagged =
    s.profile?.data.banned_phrases.filter((t) => text.toLowerCase().includes(t.toLowerCase())) || [];
  const claims = text.split(/[.!?\n]/).filter((v) => /\d|best|guarantee|always|never|only|first/i.test(v));
  return (
    <Modal title={dialog} close={() => e.open("")}>
      {dialog === "Approval status" ? (
        <>
          <strong>Server · {s.job ? stateLabel(e) : "No linked post"}</strong>
          <p>{s.job?.reason}</p>
          <small>Review notes · local only</small>
          <select
            aria-label="Local review status"
            value={item.status}
            onChange={(x) => commit({ status: x.target.value }, "Review state")}
          >
            {["Draft", "In review", "Changes requested", "Approved"].map((v) => (
              <option key={v}>{v}</option>
            ))}
          </select>
          <button className="boxed" onClick={() => e.open("Schedule")}>
            Schedule and approve
          </button>
        </>
      ) : dialog === "Spelling" ? (
        <>
          <small>Browser spellcheck · right-click underlined words to correct them.</small>
          <textarea
            spellCheck
            lang="en"
            rows={10}
            value={e.mode === "Text post" ? item.writing : d.caption}
            onChange={(x) =>
              e.mode === "Text post"
                ? commit({ writing: x.target.value }, "Spelling", true)
                : e.change({ caption: x.target.value })
            }
          />
        </>
      ) : dialog === "Accessibility" ? (
        <>
          <p>
            Text on solid background · {ratio.toFixed(2)}∶1 ·{" "}
            {ratio >= 4.5 ? "Meets AA for normal text" : "Increase contrast for normal text"}
          </p>
          {d.photo && <small>Check contrast over the image separately.</small>}
          <label>
            Alt text
            <textarea value={item.alt} onChange={(x) => commit({ alt: x.target.value }, "Alt text", true)} />
          </label>
        </>
      ) : dialog === "Caption length" ? (
        platforms.map((n) => (
          <div className="spread" key={n}>
            {n}
            <span>
              {Array.from(caption(e, n)).length} / {limits[n]}{" "}
              {Array.from(caption(e, n)).length > limits[n] ? "· Over limit" : ""}
            </span>
          </div>
        ))
      ) : dialog === "Brand consistency" ? (
        <>
          <p>
            {!s.profile
              ? "No saved brand profile."
              : flagged.length
                ? "Prohibited phrases found · " + flagged.join(", ")
                : "No prohibited phrases detected."}
          </p>
          <pre>{s.profile?.data.rules.join("\n")}</pre>
          <small>{unavailable.analysis}</small>
        </>
      ) : (
        <>
          <small>Possible claims to check manually. {unavailable.analysis}</small>
          {claims.map((v, i) => (
            <p key={i}>{v}</p>
          ))}
          <pre>{JSON.stringify(s.profile?.data.facts, null, 2)}</pre>
        </>
      )}
    </Modal>
  );
}
function Recent({ e }: { e: Editor }) {
  const [remote, set] = useState<{ id: string; input: { brief: string }; status: string }[]>([]);
  const [failure, fail] = useState("");
  useEffect(() => {
    if (e.s.owner)
      e.s
        .api("/jobs?kind=post&limit=30")
        .then(set)
        .catch((err) => fail(err.message));
  }, []);
  const prefix = e.scope + ".file.";
  const recent = Object.keys(localStorage)
    .filter((k) => k.startsWith(prefix) && !k.endsWith(".prompt"))
    .map((key) => ({
      key,
      id: key.slice(prefix.length),
      ...read<{ title: string; updated: number }>(key, { title: "", updated: 0 }),
    }))
    .sort((a, b) => b.updated - a.updated);
  return (
    <Modal title="Open recent work" close={() => e.open("")}>
      <strong>In this browser</strong>
      {recent.slice(0, 30).map((v) => (
        <a
          className="recent"
          key={v.key}
          href={"/studio?" + (remote.some((p) => p.id === v.id) ? "post=" : "local=") + v.id}
        >
          <File />
          <span>{v.title}</span>
          <small>{new Date(v.updated).toLocaleDateString()}</small>
        </a>
      ))}
      {e.s.owner && <strong>From Reviews</strong>}
      {failure && <p>{failure}</p>}
      {remote.map((v) => (
        <a className="recent" key={v.id} href={"/studio?post=" + v.id}>
          <File />
          <span>{v.input.brief}</span>
          <small>{v.status}</small>
        </a>
      ))}
    </Modal>
  );
}
export function Dialogs({ e }: { e: Editor }) {
  const { dialog, open } = e;
  const close = () => open("");
  if (dialog === "Context") return <Context e={e} />;
  if (dialog === "Comments") return <Comments e={e} />;
  if (dialog === "Schedule") return <Schedule e={e} />;
  if (dialog === "Open") return <Recent e={e} />;
  if (
    [
      "Spelling",
      "Brand consistency",
      "Approval status",
      "Caption length",
      "Unsupported claims",
      "Accessibility",
    ].includes(dialog)
  )
    return <Review e={e} />;
  if (dialog === "Shortcuts")
    return (
      <Modal title={dialog} close={close}>
        {Object.entries({
          Commands: "Ctrl / ⌘ K",
          "New line": "Enter",
          Send: "Ctrl / ⌘ Enter",
          Save: "Ctrl / ⌘ S",
          "Undo · Redo": "Ctrl Z · Ctrl Shift Z",
          Conversation: "Ctrl B",
          "Pan or play": "Space",
          Fit: "Shift 1",
          Zoom: "+ / −",
          "Focus mode": "Shift F",
          Close: "Esc",
        }).map(([label, key]) => (
          <div className="spread" key={label}>
            {label}
            <kbd>{key}</kbd>
          </div>
        ))}
      </Modal>
    );
  if (dialog === "Prompt examples")
    return (
      <Modal title={dialog} close={close}>
        {examples.map((v) => (
          <button
            className="example"
            key={v}
            onClick={() => {
              close();
              e.request(v);
            }}
          >
            {v}
          </button>
        ))}
      </Modal>
    );
  if (dialog === "Find in text")
    return (
      <Modal title={dialog} close={close}>
        <input
          data-first
          placeholder="Find in project"
          value={e.find}
          onChange={(x) => e.search(x.target.value)}
        />
        {Object.entries(e.project.tracks).map(([mode, t]) => {
          const item = t.versions[t.index].item;
          const lines = [
            item.writing,
            ...Object.values(item.captions),
            ...[item.design, ...item.slides].flatMap((d) => [d.headline, d.detail, d.caption, d.cta]),
            ...item.clips.map((c) => c.title),
          ].filter((v) => v && v.toLowerCase().includes(e.find.toLowerCase()));
          return lines.length ? (
            <section key={mode}>
              <h3>{mode}</h3>
              {Array.from(new Set(lines)).map((v, i) => (
                <p key={i}>{v}</p>
              ))}
            </section>
          ) : null;
        })}
      </Modal>
    );
  if (dialog === "Generate image" || dialog === "Narrated reel")
    return (
      <Modal title={dialog} close={close} wide>
        <div className="workspace tools">
          <Generator kind={dialog === "Generate image" ? "image" : "video"} />
        </div>
      </Modal>
    );
  return null;
}
