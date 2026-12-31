import { useState, useEffect, useRef } from "react";
import { useStudio } from "./useStudio";
import { sceneAt, initial, type Design, type Ratio, type Layer } from "./design";

export const formats = ["Image", "Carousel", "Social post", "Text post", "Reel", "Video"] as const;
export type Format = (typeof formats)[number];
export const names = { square: "1:1", feed: "4:5", portrait: "9:16", landscape: "16:9" };
export const limits = { Instagram: 2200, LinkedIn: 3000, X: 280, YouTube: 5000 };
export type Network = keyof typeof limits;
export const platforms = Object.keys(limits) as Network[];
export const examples = [
  "Photograph a ceramic espresso cup on brushed steel in soft morning light. Leave space for a two-word headline.",
  "Turn our launch notes into five slides. Start with the customer problem and finish with a product close-up.",
  "Write a 15-second coffee reel. Open on the first pour, cut to the crema and end on the café address.",
];
export type Clip = {
  title: string;
  seconds: number;
  photo?: string | null;
  offset?: number;
  voice?: string;
  transition?: string;
  volume?: number;
};
export type Pin = { x: number; y: number; text: string; time: number; slide: number; resolved: boolean };
export type Item = {
  design: Design;
  ratio: Ratio;
  slides: Design[];
  slide: number;
  variants: Design[];
  refs: string[];
  roles: Record<string, string>;
  captions: Partial<Record<Network, string>>;
  network: Network;
  writing: string;
  tags: string;
  mentions: string;
  alt: string;
  first: string;
  link: string;
  schedule?: { zone: string; when: string; targets: Network[] };
  clips: Clip[];
  cover: number;
  comments: Pin[];
  status: string;
  heading: string[];
};
type Snapshot = { item: Item; name: string; parent: number; server?: number };
type Track = { versions: Snapshot[]; index: number };
type Project = { title: string; mode: Format; tracks: Partial<Record<Format, Track>> };
const defaults = {
  left: 400,
  right: 280,
  chat: true,
  properties: true,
  theme: "dark",
  backdrop: "Canvas",
  grid: false,
  rulers: false,
  safe: false,
};
type Layout = typeof defaults;
export const unavailable = {
  mask: "Region-aware image generation needs a mask endpoint.",
  seed: "The image service does not expose seeds.",
  team: "Shared approvals and comment sync need a collaboration service.",
  speech: "Word-level cuts require a time-aligned transcript.",
  audio: "Voice and music tracks need an audio renderer.",
  publishing: "Only Instagram delivery is connected to the API.",
  analysis: "Independent claim verification runs during approval.",
} as const;
export function read<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback;
  } catch {
    return fallback;
  }
}
export function blank(mode: Format, source?: Design): Item {
  const design = {
    ...(source ?? initial("")),
    kind: (mode === "Reel" ? "reel" : mode === "Video" ? "video" : "image") as Design["kind"],
  };
  if (mode === "Video" || mode === "Reel") {
    if (!design.scenes.length) design.scenes = [{ title: design.headline, seconds: 4 }];
  }
  return {
    design,
    ratio:
      mode === "Reel" ? "portrait" : mode === "Video" ? "landscape" : mode === "Image" ? "portrait" : "feed",
    slides: [design],
    slide: 0,
    variants: [],
    refs: [],
    roles: {},
    captions: {},
    network: "Instagram",
    writing: design.caption,
    tags: "",
    mentions: "",
    alt: "",
    first: "",
    link: "",
    clips: design.scenes,
    cover: 0,
    comments: [],
    status: "Draft",
    heading: [],
  };
}
export const activeDesign = (item: Item, mode: Format) =>
  mode === "Carousel" ? item.slides[item.slide] : item.design;
const track = (item: Item): Track => ({ versions: [{ item, name: "Original", parent: -1 }], index: 0 });
export function useEditor(id: string, mediaId: string, local: string) {
  const s = useStudio(id, mediaId);
  const scope = "syntax.studio." + (s.context?.userId || "guest") + "." + (s.context?.business.id || "guest");
  const [fileKey, setKey] = useState(scope + ".file." + (id || local || mediaId || "new"));
  const [layout, setLayout] = useState(defaults);
  const [ready, setReady] = useState(false);
  const [project, setProject] = useState<Project>({
    title: "Untitled project",
    mode: "Image",
    tracks: { Image: track(blank("Image")) },
  });
  const [saved, mark] = useState("Opening…");
  const [dialog, open] = useState("");
  const [toast, tell] = useState("");
  const [focus, maximize] = useState(false);
  const [drawer, reveal] = useState("");
  const [viewport, resize] = useState(1440);
  const [zoom, scale] = useState(1);
  const [view, display] = useState("Single");
  const [selection, select] = useState<Layer>();
  const [tool, choose] = useState("Select");
  const [time, seek] = useState(0);
  const [playing, play] = useState(false);
  const [point, setPoint] = useState({ x: 0.5, y: 0.5 });
  const [planCount, setPlanCount] = useState(1);
  const [plan, planEdit] = useState("");
  const [sent, setSent] = useState("");
  const [question, ask] = useState("");
  const [variants, count] = useState(1);
  const [find, search] = useState("");
  const [platform, preview] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const last = useRef({ at: 0, key: "" });
  const redoMap = useRef<Record<string, number>>({});
  const mode = project.mode;
  const current = project.tracks[mode]!;
  const { index, versions } = current;
  const item = versions[index].item;
  const d = activeDesign(item, mode);
  const movie = mode === "Video" || mode === "Reel";
  function arrange(patch: Partial<Layout>) {
    setLayout((v) => ({ ...v, ...patch }));
  }
  useEffect(() => {
    function measure() {
      resize(innerWidth);
    }
    measure();
    window.addEventListener("resize", measure);
    setLayout({ ...defaults, ...read(scope + ".layout", {}) });
    return () => window.removeEventListener("resize", measure);
  }, [scope]);
  useEffect(() => {
    if (ready)
      try {
        localStorage.setItem(scope + ".layout", JSON.stringify(layout));
      } catch {}
  }, [layout, ready]);
  useEffect(() => {
    if (s.loading || ready) return;
    const saved = read<(Project & { stamp?: string }) | null>(fileKey, null);
    if (saved && (!id || saved.stamp === s.job?.updated_at)) setProject(saved);
    else if (saved && id && s.job) {
      const recovery = crypto.randomUUID();
      try {
        localStorage.setItem(
          scope + ".file." + recovery,
          JSON.stringify({ ...saved, title: saved.title + " (local recovery)" }),
        );
      } catch {
        tell("Storage full. Local recovery could not be saved.");
      }
    }
    if (!saved || (id && saved.stamp !== s.job?.updated_at)) {
      if (s.job || mediaId) {
        const fmt = s.d.kind === "video" ? "Video" : s.d.kind === "reel" ? "Reel" : "Image";
        const rows = s.versions.map((v, i) => ({
          item: { ...blank(fmt, v.design), refs: v.refs },
          name: v.label,
          parent: v.parent,
          server: i,
        }));
        const active = rows.length
          ? { versions: rows, index: s.index }
          : track({ ...blank(fmt, s.d), refs: s.refs });
        setProject({
          title: s.job?.input.brief?.slice(0, 70) || "Imported media",
          mode: fmt,
          tracks: { [fmt]: active },
        });
      }
    }
    const desired = new URLSearchParams(location.search).get("format") as Format;
    if (!saved && !id && formats.includes(desired)) switchTo(desired);
    setReady(true);
  }, [s.loading, ready]);
  useEffect(() => {
    if (!ready || (id && !s.job)) return;
    mark("Saving…");
    function save() {
      try {
        localStorage.setItem(
          fileKey,
          JSON.stringify({ ...project, stamp: s.job?.updated_at, updated: Date.now() }),
        );
        mark("Saved locally");
      } catch {
        mark("Storage full");
      }
    }
    const timer = setTimeout(save, 250);
    window.addEventListener("pagehide", save);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("pagehide", save);
      save();
    };
  }, [project, ready, fileKey, s.job?.updated_at]);
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => tell(""), 3500);
      return () => clearTimeout(t);
    }
  }, [toast]);
  function update(patch: Partial<Project>) {
    setProject((v) => ({ ...v, ...patch }));
  }
  function commit(patch: Partial<Item>, name = "Edit", continuous = false, server?: number) {
    if (s.locked) return;
    const group = continuous && last.current.key === mode + name && Date.now() - last.current.at < 600;
    last.current = { at: Date.now(), key: continuous ? mode + name : "" };
    setProject((p) => {
      const t = p.tracks[mode]!,
        values = t.versions.slice(),
        before = values[t.index];
      const next = {
        item: { ...before.item, ...patch },
        name,
        parent: t.index,
        server: server ?? before.server,
      };
      if (group && t.index === values.length - 1 && t.index > 0)
        values[t.index] = { ...next, parent: before.parent };
      else values.push(next);
      return { ...p, tracks: { ...p.tracks, [mode]: { versions: values, index: values.length - 1 } } };
    });
  }
  function change(p: Partial<Design>, label = "Edit " + Object.keys(p)[0], continuous = true) {
    const design = { ...d, ...p };
    commit(
      mode === "Carousel"
        ? { slides: item.slides.map((v, i) => (i === item.slide ? design : v)) }
        : { design },
      label,
      continuous,
    );
  }
  function go(i: number) {
    if (!versions[i]) return;
    const server = versions[i].server;
    if (server !== undefined && s.versions[server]) s.restore(server);
    if (i === versions[index].parent) redoMap.current[mode + i] = index;
    last.current.key = "";
    update({ tracks: { ...project.tracks, [mode]: { versions, index: i } } });
    select(undefined);
    play(false);
    seek(0);
  }
  function switchTo(next: Format, copy = false) {
    const existing = project.tracks[next];
    const start = blank(
      next,
      copy ? { ...d, caption: mode === "Text post" ? item.writing : d.caption } : undefined,
    );
    if (copy) {
      start.refs = item.refs;
      start.roles = item.roles;
    }
    const nextTrack =
      copy && existing
        ? {
            versions: [
              ...existing.versions,
              { item: start, parent: existing.index, name: "Repurposed " + mode },
            ],
            index: existing.versions.length,
          }
        : existing || track(start);
    update({ mode: next, tracks: { ...project.tracks, [next]: nextTrack } });
    last.current.key = "";
    select(undefined);
    scale(1);
    display("Single");
    seek(0);
    play(false);
    preview("");
    choose("Select");
  }
  function toggle(panel: "chat" | "properties") {
    maximize(false);
    if (viewport < (panel === "chat" ? 860 : 1280)) reveal(drawer === panel ? "" : panel);
    else arrange({ [panel]: !layout[panel] });
  }
  const redo = redoMap.current[mode + index] ?? versions.map((v) => v.parent).lastIndexOf(index);
  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      tell("Copied");
    } catch {
      tell("Clipboard access unavailable");
    }
  }
  const ids = [
    ...new Set(
      [
        ...item.refs,
        ...[
          d,
          ...item.slides,
          ...item.variants,
          ...item.clips,
          ...versions.map((v) => v.item.design),
        ].flatMap((a) => [a.photo, "logo" in a ? a.logo : null]),
      ].filter((v): v is string => !!v),
    ),
  ];
  useEffect(() => s.include(ids), [ids.join()]);
  useEffect(() => {
    if (ready) {
      s.write(read(fileKey + ".prompt", ""));
    }
  }, [ready]);
  useEffect(() => {
    if (ready)
      try {
        localStorage.setItem(fileKey + ".prompt", JSON.stringify(s.prompt));
      } catch {}
  }, [s.prompt]);
  function attach(files: File[]) {
    if (!files.length) return;
    if (item.refs.length + files.length > 8) return s.report("Choose up to eight files.");
    void s.run("Adding references", async () => {
      const added: typeof s.library = [];
      for (const f of files)
        added.push(
          await s.upload(/\.(md|txt)$/i.test(f.name) ? new Blob([f], { type: "text/plain" }) : f, f.name),
        );
      s.setLibrary((lib) => [...added, ...lib]);
      const roles = { ...item.roles };
      for (const f of added) roles[f.id] = /^(image|video)/.test(f.mime) ? "Product" : "Source text";
      const photo = added.find((a) => /^(image|video)/.test(a.mime));
      const design = photo && !d.photo ? { ...d, photo: photo.id } : d;
      commit(
        {
          refs: [...item.refs, ...added.map((a) => a.id)],
          roles,
          ...(mode === "Carousel"
            ? { slides: item.slides.map((a, i) => (i === item.slide ? design : a)) }
            : { design }),
        },
        "Add references",
      );
    });
  }
  async function send(brief = s.prompt, approved = false, regen = false) {
    if (!brief.trim() || s.busy || s.locked) return;
    if (viewport < 860) reveal("chat");
    else arrange({ chat: true });
    maximize(false);
    ask("");
    s.report("");
    const words = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
    const token = brief
      .match(/\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)[ -]slides?\b/i)?.[1]
      ?.toLowerCase();
    const proposed = token ? Math.min(10, Number(token) || words.indexOf(token)) : 0;
    const all =
      mode === "Carousel" && (/all slides/i.test(brief) || (item.slides.length === 1 && proposed > 1));
    const requested = all ? Math.max(item.slides.length, proposed) : variants;
    if (!approved && (brief.length > 1200 || requested > 1 || all)) {
      setPlanCount(requested);
      planEdit(
        "1. Use the brief and " +
          item.refs.length +
          " references to produce " +
          mode.toLowerCase() +
          " content.\n2. Compose for " +
          names[item.ratio] +
          ", preserving the brand rules.\n3. Prepare " +
          requested +
          (all ? " slides" : requested > 1 ? " directions" : " direction") +
          " for review.",
      );
      s.write(brief);
      open("Review plan");
      return;
    }
    open("");
    if (!s.owner) {
      ask("Sign in as the business owner to send a brief. You can edit and export locally.");
      return;
    }
    if (!s.profile) {
      ask(
        "The business profile is missing. I need the business description, audience and voice before generation can run.",
      );
      return;
    }
    open("");
    setSent(brief);
    const target = { ...d, caption: (mode === "Text post" ? item.writing : d.caption).slice(0, 2200) };
    const mentions: unknown[] = [...brief.matchAll(/@(v|slide|scene)(\d+)/gi)].map((m) => {
      const i = +m[2] - 1;
      const data =
        m[1].toLowerCase() === "v"
          ? versions[i]?.item.design
          : m[1].toLowerCase() === "slide"
            ? item.slides[i]
            : item.clips[i];
      return [m[0], data];
    });
    if (brief.includes("@selection") && selection)
      mentions.push(["@selection", { [selection]: d[selection] }]);
    const details = item.refs
      .map((k) => [s.library.find((a) => a.id === k)?.label, item.roles[k]])
      .filter((x) => x[0]);
    const notes = [
      mode + " · " + names[item.ratio],
      mentions.length ? "Referenced content " + JSON.stringify(mentions) : "",
      details.length ? "File roles " + JSON.stringify(details) : "",
      approved ? plan : "",
      mode === "Text post" ? "Return the writing in caption. Typography only. No image_prompt." : "",
      mode === "Carousel" ? "Slide " + (item.slide + 1) + " of " + item.slides.length : "",
    ]
      .filter(Boolean)
      .join("\n");
    try {
      let prior = s.job;
      const results: Design[] = [];
      const slides = item.slides.slice();
      while (all && slides.length < requested)
        slides.push({ ...d, headline: "", detail: "", cta: "", caption: "" });
      for (let n = 0; n < (all ? slides.length : variants); n++) {
        const prompt =
          brief +
          "\n" +
          (all
            ? notes.replace(
                /Slide [0-9]+ of [0-9]+/,
                "Slide " +
                  (n + 1) +
                  " of " +
                  slides.length +
                  ". Generate only this slide. Previous slides: " +
                  JSON.stringify(results.map((v) => v.headline)),
              )
            : notes) +
          (variants > 1
            ? "\nDirection " + (n + 1) + " of " + variants + ". Vary the layout and palette."
            : "");
        const result = await s.submit(
          "generate",
          { design: all ? slides[n] : target, refs: item.refs },
          prompt,
          prior ? (n > 0 || !s.job ? prior.result.studio!.current : (versions[index].server ?? s.index)) : -1,
          item.ratio,
          false,
          regen,
          prior,
        );
        prior = result;
        const studio = result.result.studio!;
        const next = studio.versions[studio.current].design;
        results.push(next);
        if (mode === "Carousel") slides[all ? n : item.slide] = next;
        const patch: Partial<Item> = mode === "Carousel" ? { slides: slides.slice() } : { design: next };
        if (mode === "Text post") patch.writing = next.caption;
        if (movie) {
          const single = brief.startsWith("Regenerate only scene") ? sceneAt(d, time).i : -1;
          const clips =
            single < 0
              ? next.scenes.map((v, j) => ({ ...item.clips[j], ...v }))
              : item.clips.map((c, j) =>
                  j === single
                    ? {
                        ...c,
                        title: (next.scenes[j] || next.scenes[0])?.title || next.headline,
                        photo: next.photo,
                      }
                    : c,
                );
          patch.clips = clips;
          patch.design = { ...(single < 0 ? next : d), scenes: clips };
        }
        if (!all && variants > 1) patch.variants = results.slice();
        commit(patch, "Generated " + (n + 1), false, studio.current);
        setKey(scope + ".file." + result.id);
      }
      try {
        localStorage.setItem(
          scope + ".history",
          JSON.stringify([brief, ...read<string[]>(scope + ".history", [])].slice(0, 60)),
        );
      } catch {}
      s.write("");
      planEdit("");
      count(1);
    } catch (err) {
      s.report(
        err instanceof DOMException && err.name === "AbortError"
          ? "Stopped waiting. A submitted request may still finish on the server."
          : err instanceof Error
            ? err.message
            : "Could not generate this design.",
      );
    } finally {
      setSent("");
    }
  }
  async function save(approve = false, instagram = false) {
    if (s.busy) return;
    if (!s.owner || s.locked) {
      tell(saved);
      return;
    }
    if (mode === "Carousel" || mode === "Text post" || mode === "Social post") {
      tell("Saved locally. Server sync for this format is unavailable.");
      return;
    }
    try {
      const result = await s.submit(
        approve ? "approve" : "save",
        { design: d, refs: item.refs },
        "",
        s.job ? (versions[index].server ?? s.index) : -1,
        item.ratio,
        instagram,
      );
      if (!approve) {
        setKey(scope + ".file." + result.id);
        tell("Saved current post to Reviews");
        commit({}, "Server save", false, result.result.studio!.current);
      }
    } catch (err) {
      s.report(err instanceof Error ? err.message : "Save failed.");
    }
  }
  function editText(key: "headline" | "detail" | "cta", value: string) {
    const i = movie ? sceneAt(d, time).i : -1;
    if (i >= 0 && key === "headline") {
      const clips = item.clips.map((v, j) => (i === j ? { ...v, title: value } : v));
      commit({ clips, design: { ...d, scenes: clips } }, "Scene title", true);
    } else change({ [key]: value.slice(0, key === "cta" ? 60 : key === "detail" ? 240 : 160) });
  }
  function request(prompt: string) {
    s.write(prompt);
    maximize(false);
    arrange({ chat: true });
    if (viewport < 860) reveal("chat");
    setTimeout(() => document.querySelector<HTMLTextAreaElement>(".brief textarea")?.focus(), 100);
  }
  function pin(x: number, y: number) {
    setPoint({ x, y });
    open("Comments");
  }
  function renameVersion(i: number, name: string) {
    update({
      tracks: {
        ...project.tracks,
        [mode]: { index, versions: versions.map((v, j) => (i === j ? { ...v, name } : v)) },
      },
    });
  }
  return {
    planCount,
    request,
    pin,
    point,
    renameVersion,
    editText,
    attach,
    save,
    send,
    plan,
    planEdit,
    question,
    sent,
    s,
    scope,
    ready,
    project,
    update,
    mode,
    layout,
    arrange,
    reset: () => setLayout(defaults),
    saved,
    dialog,
    open,
    toast,
    tell,
    focus,
    maximize,
    drawer,
    reveal,
    viewport,
    zoom,
    scale,
    view,
    display,
    selection,
    select,
    tool,
    choose,
    time,
    seek,
    playing,
    play,
    variants,
    count,
    find,
    search,
    platform,
    preview,
    input,
    item,
    d,
    movie,
    commit,
    change,
    go,
    index,
    versions,
    switchTo,
    toggle,
    redo,
    copy,
    fileKey,
    setKey,
  };
}
export type Editor = ReturnType<typeof useEditor>;
