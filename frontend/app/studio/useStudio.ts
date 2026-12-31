import { guestMedia } from "./local-media";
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
import { render } from "./exports";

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

  const [index, select] = useState(-1);
  const [when, schedule] = useState("");
  const [orientation, orient] = useState<Ratio>("portrait");
  const [error, report] = useState("");
  const [phase, progress] = useState("");
  const [loading, load] = useState(true);
  const [prompt, write] = useState("");
  const [campaign, campaignRecords] = useState<Trace[]>([]);
  const urls = useRef<Record<string, string>>({});
  const stopRef = useRef<AbortController | null>(null);
  const [extra, include] = useState<string[]>([]);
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
  }
  async function assetURL(key: string) {
    return urls.current[key] || (await api("/assets/" + key)).url;
  }
  useEffect(() => {
    let alive = true;
    if (!context) {
      guestMedia()
        .then((rows) => {
          if (!alive) return;
          for (const { asset, file } of rows) urls.current[asset.id] = URL.createObjectURL(file);
          setLibrary(rows.map((v) => v.asset));
        })
        .catch(() => report("Browser storage is unavailable. Export before leaving."))
        .finally(() => alive && load(false));
      return () => {
        alive = false;
      };
    }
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
    ...new Set([
      ...extra,
      ...currentIds,
      previous?.photo,
      previous?.logo,
      version?.design.photo,
      version?.design.logo,
    ]),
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
      const asset = { id: key, mime: file.type, label: name };
      if (!context) await guestMedia(asset, file);
      return asset;
    }
    return api("/studio/files?label=" + encodeURIComponent(name), file);
  }
  async function submit(
    action: "save" | "approve" | "generate",
    source: Draft,
    instruction: string,
    parent: number,
    orientation: Ratio,
    instagram = false,
    regenerate = false,
    prior = job,
    iso?: string,
  ) {
    if (!context || !owner || locked) throw Error("Sign in as a business owner to send this brief.");
    const controller = new AbortController();
    stopRef.current = controller;
    const signal = controller.signal;
    const d = source.design;
    progress(
      action === "generate"
        ? "Preparing brief"
        : action === "approve"
          ? "Rendering approval media"
          : "Saving draft",
    );
    try {
      let output;
      if (action === "approve") {
        const fmt = d.kind === "image" ? "jpg" : "mp4";
        output = await upload(
          await render(d, orientation, media, fmt, progress),
          "Approved " + orientation + "." + fmt,
        );
      }
      const refs = [...source.refs];
      if (Array.from(instruction).length > 3000) {
        const chars = Array.from(instruction);
        const chunks = Math.ceil(chars.length / 8000);
        if (refs.length + chunks > 8)
          throw Error("This brief needs " + chunks + " attachment slots. Remove a reference to continue.");
        for (let i = 0; i < chunks; i++) {
          signal.throwIfAborted();
          const file = await upload(
            new Blob([chars.slice(i * 8000, (i + 1) * 8000).join("")], { type: "text/plain" }),
            "Brief " + (i + 1) + " of " + chunks + ".txt",
          );
          refs.push(file.id);
        }
        instruction =
          "Use the complete attached Brief 1 through " +
          chunks +
          " in order as my creative brief. Follow the brand rules.";
      }
      const response = await requestResponse(
        context.token,
        {
          method: "POST",
          signal,
          body: JSON.stringify({
            action,
            design: d,
            refs,
            post_id: prior?.id,
            updated_at: prior?.updated_at,
            parent,
            scheduled_at: iso ?? (when ? new Date(when).toISOString() : null),
            instruction: action === "generate" ? instruction : "",
            regenerate,
            render: output?.id,
            orientation: orientation === "landscape" ? "landscape" : "portrait",
            instagram,
          }),
        },
        "/" + context.business.id + "/studio/edit",
      );
      const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
      let buffer = "";
      while (true) {
        const { done, value } = await reader.read();
        if (done) throw Error("Connection closed. Reopen the post to check its last version.");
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
            setJob(saved);
            if (action === "approve") {
              const date = localTime(saved.scheduled_at || iso) || when;
              router.push("/calendar" + (date ? "?date=" + date.slice(0, 10) : ""));
              return saved;
            }
            const studio = saved.result.studio!;
            restore(studio.current, studio.versions);
            if (action === "generate") setLibrary(await api("/assets"));
            if (!prior) window.history.replaceState(window.history.state, "", "/studio?post=" + saved.id);
            return saved;
          }
        }
      }
    } finally {
      stopRef.current = null;
      progress("");
    }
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
    phase,
    busy,
    loading,
    error,
    report,
    submit,
    when,
    schedule,
    orientation,
    orient,
    copyWithFiles,
    include,
    api,
    assetURL,
    upload,
    setLibrary,
    run,
    progress,
    stop: () => stopRef.current?.abort(),
  };
}
