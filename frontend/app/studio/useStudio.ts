import { useContext, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { request, requestResponse } from "@/lib/api";
import { BusinessContext, type Asset, type Profile } from "@/lib/marketing";
import {
  type Design,
  type Post,
  type Version,
  type Media,
  type Ratio,
  type Trace,
  initial,
  decode,
  dimensions,
} from "./design";
import { download, render, type Format } from "./exports";

type Draft = { design: Design; refs: string[] };
const message = (e: unknown) => (e instanceof Error ? e.message : "Request failed.");
const localTime = (iso?: string) => {
  if (!iso) return "";
  const date = new Date(iso);
  return new Date(+date - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};

export function useStudio(id: string, mediaId: string) {
  const context = useContext(BusinessContext);
  const owner = context?.business.role === "owner";
  const router = useRouter();
  const [job, setJob] = useState<Post>();
  const [profile, setProfile] = useState<Profile>(null);
  const [library, setLibrary] = useState<Asset[]>([]);
  const [media, setMedia] = useState<Media>({});
  const [draft, setDraft] = useState<Draft>({
    design: initial(context?.business.name || "SyntaxAI"),
    refs: [],
  });
  const [past, back] = useState<Draft[]>([]),
    [future, forward] = useState<Draft[]>([]);
  const [index, select] = useState(-1);
  const [when, schedule] = useState("");
  const [orientation, orient] = useState<Ratio>("portrait");
  const [error, report] = useState("");
  const [phase, progress] = useState("");
  const [loading, load] = useState(!!context);
  const [prompt, write] = useState("");
  const [campaign, campaignRecords] = useState<Trace[]>([]);
  const urls = useRef<Record<string, string>>({});
  const last = useRef(0);
  const versions = job?.result?.studio?.versions ?? [];
  const version = versions[index];
  const chain: Version[] = [];
  for (let i = index; i >= 0 && versions[i]; i = versions[i].parent) chain.unshift(versions[i]);
  const records = [...campaign, ...(job?.result?.records ?? []), ...chain.flatMap((v) => v.records)];
  const locked =
    !!(id && !job && !loading) ||
    (!!job && !["ready", "review", "blocked", "escalated"].includes(job.status));
  const busy = !!phase || loading;
  const { design: d, refs } = draft;
  const currentIds = [...new Set([d.photo, d.logo, ...refs].filter((v): v is string => !!v))];
  const project = {
    post: {
      id: job?.id,
      input: job?.input,
      visual_brief: job?.result?.visual_brief,
      status: job?.status,
      scheduled_at: when ? new Date(when).toISOString() : null,
      version: index + 1,
    },
    brand: profile,
    references: library
      .filter((a) => currentIds.includes(a.id))
      .map(({ id, label, mime }) => ({ id, label, mime })),
    conversation: chain
      .filter((v) => v.instruction)
      .map((v) => ({ user: v.instruction, assistant: v.reply })),
    renderer: {
      design: d,
      dimensions,
      ...(d.kind !== "image" ? { fps: 24, codec: "avc", audio: false } : {}),
    },
    requests: records,
  };
  function api(path: string, body?: Blob) {
    if (!context) throw Error("Sign in as the business owner.");
    return request(context.token, body ? { method: "POST", body } : {}, "/" + context.business.id + path);
  }
  function restore(i: number, source = versions) {
    const v = source[i];
    select(i);
    setDraft({ design: v.design, refs: v.refs });
    back([]);
    forward([]);
    last.current = 0;
  }
  function change(part: Partial<Design>, files = refs) {
    if (busy || locked) return;
    if (Date.now() - last.current > 350) back((p) => [...p.slice(-59), draft]);
    last.current = Date.now();
    forward([]);
    setDraft({ design: { ...d, ...part }, refs: files });
  }
  const redoBranches = useRef(new Map<number, number>());
  const redoIndex = redoBranches.current.get(index) ?? versions.map((v) => v.parent).lastIndexOf(index);
  function undo() {
    if (past.length) {
      forward([draft, ...future]);
      setDraft(past[past.length - 1]);
      back(past.slice(0, -1));
      last.current = 0;
    } else if (version?.parent >= 0) {
      redoBranches.current.set(version.parent, index);
      restore(version.parent);
    }
  }
  function redo() {
    if (future.length) {
      back([...past, draft]);
      setDraft(future[0]);
      forward(future.slice(1));
      last.current = 0;
    } else if (redoIndex >= 0) restore(redoIndex);
  }
  async function assetURL(key: string) {
    return urls.current[key] || (await api("/assets/" + key)).url;
  }
  useEffect(() => {
    if (!context) return;
    let alive = true;
    async function start() {
      const [brand, assets, post]: [Profile, Asset[], Post | undefined] = await Promise.all([
        api("/brand"),
        api("/assets"),
        id && owner ? api("/jobs/" + encodeURIComponent(id)) : undefined,
      ]);
      if (!alive) return;
      setLibrary(assets);
      setProfile(brand);
      if (post && post.kind !== "post") throw Error("Open a post from Reviews.");
      if (post?.input.campaign_id) {
        const plan = await api("/jobs/" + post.input.campaign_id);
        if (!alive) return;
        campaignRecords(plan.result?.records ?? []);
      }
      setJob(post);
      schedule(localTime(post?.scheduled_at));
      const saved = post?.result?.studio;
      if (saved) {
        restore(saved.current, saved.versions);
        return;
      }
      const photo =
        post?.input.asset_id ||
        assets.find((a) => a.id === mediaId && /^(image|video)/.test(a.mime))?.id ||
        null;
      const movie = assets.find((a) => a.id === photo)?.mime === "video/mp4";
      setDraft({
        design: {
          ...initial(context!.business.name),
          logo: brand?.data.logo_id || null,
          photo,
          caption: post?.result?.text || "",
          kind: movie ? "reel" : "image",
          headline: photo ? "" : context!.business.name,
          shade: photo ? 0 : 15,
        },
        refs: photo ? [photo] : [],
      });
    }
    start()
      .catch((e) => alive && report(message(e)))
      .finally(() => alive && load(false));
    return () => {
      alive = false;
    };
  }, [id, mediaId, context?.business.id]);
  useEffect(
    () => () => {
      Object.values(urls.current).forEach((u) => URL.revokeObjectURL(u));
    },
    [],
  );
  const previous = versions[version?.parent]?.design;
  const required = [
    ...new Set([...currentIds, previous?.photo, previous?.logo, version?.design.photo, version?.design.logo]),
  ];
  useEffect(() => {
    let alive = true;
    for (const key of required) {
      const file = library.find((a) => a.id === key);
      if (!key || media[key] || !file || !file.mime.match(/^(video|image)/)) continue;
      assetURL(key)
        .then((url) => decode(file, url))
        .then((el) => {
          if (alive) setMedia((m) => ({ ...m, [key]: el }));
        })
        .catch((e) => alive && report(message(e)));
    }
    return () => {
      alive = false;
    };
  }, [required.join(), library]);
  async function run(label: string, fn: () => Promise<void>) {
    if (busy) return;
    report("");
    progress(label);
    try {
      await fn();
    } catch (e) {
      report(message(e));
    } finally {
      progress("");
    }
  }
  async function upload(file: Blob, name: string): Promise<Asset> {
    if (!owner) {
      const key = crypto.randomUUID();
      urls.current[key] = URL.createObjectURL(file);
      return { id: key, mime: file.type, label: name };
    }
    return api("/studio/files?label=" + encodeURIComponent(name), file);
  }
  function attach(files: File[]) {
    if (files.length + refs.length > 8) return report("Use up to eight references.");
    void run("Adding references", async () => {
      const added: Asset[] = [];
      for (const file of files) {
        const body = file.name.match(/\.(txt|md)$/i) ? new Blob([file], { type: "text/plain" }) : file;
        added.push(await upload(body, file.name));
      }
      setLibrary((old) => [...added, ...old]);
      const photo = added.find((a) => a.mime.match(/^(image|video)/));
      change(
        photo && !d.photo ? { photo: photo.id, kind: photo.mime === "video/mp4" ? "video" : d.kind } : {},
        [...refs, ...added.map((a) => a.id)],
      );
    });
  }
  async function submit(
    action: "generate" | "save" | "approve",
    instruction = prompt,
    regenerate = false,
    instagram = false,
  ) {
    if (!context || !owner || locked || busy) return;
    await run(action === "approve" ? "Rendering approval media" : "Saving draft", async () => {
      let output;
      if (action === "approve") {
        const format = d.kind === "image" ? "jpg" : "mp4";
        output = await upload(
          await render(d, orientation, media, format, progress),
          "Approved " + orientation + "." + format,
        );
      }
      const response = await requestResponse(
        context.token,
        {
          method: "POST",
          body: JSON.stringify({
            ...draft,
            action,
            post_id: job?.id,
            updated_at: job?.updated_at,
            parent: index,
            scheduled_at: when ? new Date(when).toISOString() : null,
            instruction: action === "generate" ? instruction : "",
            regenerate,
            render: output?.id,
            orientation,
            instagram,
          }),
        },
        "/" + context.business.id + "/studio/edit",
      );
      const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) throw Error("Connection closed early. Reload to check for a saved version.");
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop()!;
        for (const line of lines) {
          if (!line) continue;
          const event = JSON.parse(line);
          if (event.error) throw Error(event.error);
          if (event.phase) progress(event.phase);
          if (event.job) {
            const saved: Post = event.job;
            if (action === "approve") {
              router.push("/calendar" + (when ? "?date=" + when.slice(0, 10) : ""));
              return;
            }
            const studio = saved.result.studio!;
            setJob(saved);
            restore(studio.current, studio.versions);
            if (action === "generate") {
              write("");
              setLibrary(await api("/assets"));
              setProfile(await api("/brand"));
            }
            if (!job) window.history.replaceState(window.history.state, "", "/studio?post=" + saved.id);
            return;
          }
        }
      }
    });
  }
  async function copyWithFiles() {
    const images: Record<string, string> = {};
    for (const record of records) {
      if (record.type !== "image") continue;
      for (const v of Object.values(record.request.multipart as Record<string, string | { id: string }>)) {
        if (typeof v === "string" || images[v.id]) continue;
        const res = await fetch(await assetURL(v.id));
        if (!res.ok) throw Error("Reference unavailable");
        const file = await res.blob();
        images[v.id] = await new Promise<string>((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result).split(",")[1]);
          reader.onerror = reject;
          reader.readAsDataURL(file);
        });
      }
    }
    await navigator.clipboard.writeText(JSON.stringify({ ...project, files_base64: images }, null, 2));
  }
  function saveFile(f: Format, libraryOnly = false) {
    return run("Preparing " + f.toUpperCase(), async () => {
      const blob = await render(d, orientation, media, f, progress, { ...project, versions }, async () => {
        const files: Record<string, Uint8Array> = {};
        const all = new Set([
          ...currentIds,
          ...versions.flatMap((v) => [v.design.photo, v.design.logo, ...v.refs]),
        ]);
        for (const key of all) {
          if (!key) continue;
          const a = library.find((a) => a.id === key);
          const res = await fetch(await assetURL(key));
          if (!res.ok) throw Error("Could not include " + a?.label);
          files["references/" + key + "." + (a?.mime === "text/plain" ? "txt" : a?.mime.split("/")[1])] =
            new Uint8Array(await res.arrayBuffer());
        }
        return files;
      });
      if (libraryOnly) {
        const asset = await upload(blob, d.headline || "Studio export");
        setLibrary((old) => [asset, ...old]);
      } else download(blob, "SyntaxAI-" + orientation + "-v" + Math.max(1, index + 1) + "." + f);
    });
  }
  return {
    d,
    refs,
    media,
    profile,
    job,
    owner,
    context,
    locked,
    prompt,
    write,
    library,
    project,
    records,
    chain,
    versions,
    index,
    restore,
    version,
    undo,
    redo,
    canUndo: !!past.length || version?.parent >= 0,
    canRedo: !!future.length || redoIndex >= 0,
    change,
    phase,
    busy,
    loading,
    error,
    report,
    submit,
    saveFile,
    attach,
    when,
    schedule,
    orientation,
    orient,
    copyWithFiles,
    modified: !!past.length,
    dirty:
      !!past.length ||
      index !== (job?.result?.studio?.current ?? -1) ||
      when !== localTime(job?.scheduled_at),
  };
}
