"use client";

import { useState } from "react";
import { RefreshCw } from "lucide-react";
import { useAction, useBusiness, type Asset } from "@/lib/marketing";

export function Feedback({ error, notice, pending, reload }: {
  error: string; notice?: string; pending?: boolean; reload?: () => void;
}) {
  if (error) return <div className="failure" role="alert">{error} {reload &&
    <button type="button" onClick={reload}>Try again</button>}</div>;
  if (pending || notice) return <p className="feedback" role="status">{pending ? "Working…" : notice}</p>;
  return null;
}

export function Refresh({ reload }: { reload: () => void }) {
  return <button type="button" onClick={reload} className="secondary"><RefreshCw size={15}/> Refresh</button>;
}

export function AssetPicker({ assets, imagesOnly, label = "Attach media", initial, name = "asset_id" }: {
  assets?: Asset[]; imagesOnly?: boolean; label?: string; initial?: string | null; name?: string;
}) {
  const choices = assets?.filter(a => a.mime === "image/jpeg" ||
    (name === "logo_id" && a.mime === "image/png") || (!imagesOnly && a.mime === "video/mp4")) ?? [];
  return <label>{label}
    <select name={name} defaultValue={initial ?? ""} key={String(!!assets)}>
      <option value="">None</option>
      {initial && !choices.some(a => a.id === initial) && <option value={initial}>Current attachment</option>}
      {choices.map(asset => <option key={asset.id} value={asset.id}>{asset.label}</option>)}
    </select>
  </label>;
}

export function AssetPreview({ id, video = false, documentFile = false }: { id: string; video?: boolean; documentFile?: boolean }) {
  const { api } = useBusiness();
  const [url, setUrl] = useState("");
  const action = useAction();
  return <div className="stack">
    <button type="button" className="secondary" disabled={action.pending} onClick={() => {
      if (url) return setUrl("");
      void action.run(async () => setUrl((await api<{url: string}>("/assets/" + id)).url));
    }}>{url ? "Hide preview" : documentFile ? "Get document link" : "Preview media"}</button>
    <Feedback {...action} />
    {url && <>
      {!documentFile && (video ? <video controls src={url} className="preview"/> : <img src={url} alt="Attachment" className="preview"/>)}
      <a className="text-link" href={url} target="_blank" rel="noreferrer">Open original</a>
    </>}
  </div>;
}

export async function uploadImage(api: ReturnType<typeof useBusiness>["api"], file: Blob, label: string) {
  if (file.size > 10_000_000) throw new Error("Choose an image under 10 MB.");
  return api<Asset>("/assets?label=" + encodeURIComponent(label), "POST", file);
}
