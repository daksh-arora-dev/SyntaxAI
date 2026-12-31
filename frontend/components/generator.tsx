"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useAction, useBusiness, useData, type Asset, type Job, type Profile } from "@/lib/marketing";
import { AssetPicker, Feedback } from "./tools";
import { JobList } from "./jobs";

const prompts = {
  brand: ["Describe your products and customers", "Suggest brand profile"],
  campaign: ["Campaign brief", "Plan campaign"],
  post: ["What should this post say?", "Draft post"],
  image: ["Image prompt or poster headline", "Create image"],
  video: ["Reel headline", "Render reel"],
  insights: ["Question about your results", "Analyze results"],
};

export function Generator({ kind, onSelect }: {
  kind: keyof typeof prompts;
  onSelect?: (job: Job) => void;
}) {
  const { api } = useBusiness();
  const profile = useData<Profile>(kind === "brand" ? null : "/brand");
  const assets = useData<Asset[]>(["brand","post","video","image"].includes(kind) ? "/assets" : null);
  const action = useAction();
  const [version, setVersion] = useState(0);
  const [mode, setMode] = useState("fast");
  const [count, setCount] = useState(3);
  const [slots, setSlots] = useState(false);
  const last = useRef<{ payload: string; key: string } | null>(null);
  const [label, button] = prompts[kind];

  return <div className="stack">
    {profile.data === null && <p className="panel"><Link href="/brand">Save your brand profile first →</Link></p>}
    <Feedback {...profile}/><Feedback {...assets}/>
    <form className="panel stack" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      void action.run(async () => {
        if (mode === "poster" && !data.get("asset_id")) throw new Error("Choose a background image from the brand library.");
        const body = {
          kind, brief: data.get("brief"), asset_id: data.get("asset_id") || null,
          style: data.get("style") || "", count, image_mode: mode,
          narration: data.get("narration") || "",
          auto_generate: !!data.get("auto_generate"), lead_hours: Number(data.get("lead_hours") || 24),
          slots: data.getAll("slot").map(value => ({at: new Date(String(value)).toISOString()})),
        };
        const payload = JSON.stringify(body);
        if (last.current?.payload !== payload) last.current = { payload, key: crypto.randomUUID() };
        await api("/jobs", "POST", body, undefined, last.current.key);
        last.current = null;
        setVersion(i => i + 1);
      }, "Queued. The worker will process this request.");
    }}>
      <label>{label}<textarea name="brief" required rows={3} maxLength={kind === "video" ? 180 : 4000}/></label>
      {["campaign","post"].includes(kind) && <label>Writing style (optional)<input name="style" maxLength={100}/></label>}
      {kind === "campaign" && <>
        <label>Number of posts<input type="number" min={1} max={14} required value={count || ""} onChange={e => setCount(Number(e.target.value))}/></label>
        <label className="check"><input type="checkbox" checked={slots} onChange={e => setSlots(e.target.checked)}/> Include publishing times</label>
        {slots && <>
          <label className="check"><input type="checkbox" name="auto_generate"/> Automatically generate artwork and calendar drafts for review</label>
          <label>Hours before each post<input type="number" name="lead_hours" defaultValue={24} min={1} max={720}/></label>
          <small>Choose future times on distinct days. You confirm delivery during review.</small>
          {Array.from({ length: Math.min(14, count) }, (_, i) => <label key={i}>Time {i + 1}<input type="datetime-local" name="slot" required/></label>)}
        </>}
      </>}
      {kind === "image" && <label>Image engine<select value={mode} onChange={e => setMode(e.target.value)}>
        <option value="fast">FLUX.1 Schnell</option><option value="quality">FLUX.2 Klein</option>
        <option value="poster">Poster from an image</option><option value="local">Stable Diffusion on worker</option>
      </select></label>}
      {kind === "video" && <label>Narration (optional)<textarea name="narration" maxLength={1000}/></label>}
      {(kind === "post" || kind === "brand" || kind === "video" || mode === "poster") &&
        <AssetPicker assets={assets.data} imagesOnly={kind !== "post"} label={kind === "post" ? "Attach media" : "Reference image"}/>}
      <div className="actions">
        <button className="primary" disabled={action.pending || (kind !== "brand" && !profile.data)}>{button}</button>
        {kind === "post" && <Link href="/reviews">View all reviews →</Link>}
      </div>
      <Feedback {...action}/>
    </form>
    <JobList key={version} kind={kind} title="Recent requests" assets={assets.data} onSelect={onSelect}>
      No {kind} requests for this business yet.
    </JobList>
  </div>;
}
