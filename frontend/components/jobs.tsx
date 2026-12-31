"use client";

import { useState, type ReactNode } from "react";
import Link from "next/link";
import { download, localTime, useAction, useBusiness, useData, type Asset, type Job } from "@/lib/marketing";
import { AssetPicker, AssetPreview, Feedback, Refresh } from "./tools";

const busyStates = ["queued", "running", "sending"];
const editable = ["review", "escalated", "blocked", "approved"];

export function JobList({ kind, title, assets, children, onSelect, status = "" }: {
  kind: Job["kind"]; title: string; assets?: Asset[]; children?: ReactNode;
  onSelect?: (job: Job) => void; status?: string;
}) {
  const [page, setPage] = useState(0);
  const query = "/jobs?kind=" + kind + "&limit=11&offset=" + page * 10 + (status ? "&status=" + status : "");
  const jobs = useData<Job[]>(query, true);
  return <div className="stack">
    <div className="between"><h2>{title}</h2><Refresh reload={jobs.reload}/></div>
    <Feedback {...jobs}/>
    {!jobs.error && !jobs.data && <p>Loading…</p>}
    {jobs.data?.length === 0 && <div className="panel empty">{page ? "No more results." : children}</div>}
    {jobs.data?.slice(0, 10).map(job =>
      <JobCard key={job.id + job.status} job={job} refresh={jobs.reload} assets={assets} onSelect={onSelect}/>)}
    {(page > 0 || (jobs.data?.length ?? 0) > 10) && <div className="between">
      <button className="secondary" disabled={!page} onClick={() => setPage(page - 1)}>Previous</button>
      <button className="secondary" disabled={(jobs.data?.length ?? 0) <= 10} onClick={() => setPage(page + 1)}>Next</button>
    </div>}
  </div>;
}

export function JobCard({ job, refresh, assets, onSelect }: {
  job: Job; refresh: () => void; assets?: Asset[]; onSelect?: (job: Job) => void;
}) {
  const { api } = useBusiness();
  const action = useAction();
  const { result, status, kind, input } = job;
  const assetId = result?.asset_id || input.asset_id;
  const base = "/jobs/" + job.id;
  const [delivering, setDelivering] = useState(false);
  const [exported, setExported] = useState<{text: string; media?: string}>();
  const [promoted, setPromoted] = useState<number[]>([]);
  const isDraft = kind === "post" || kind === "reply";
  const manualRequired = job.version >= 4 || status === "escalated";

  function update(path: string, data?: unknown) {
    void action.run(async () => {
      await api(base + "/" + path, "POST", data);
      refresh();
    }, "Request accepted.");
  }

  return <article className="panel stack">
    <div className="between">
      <span className="status" data-state={status}>{status}</span>
      <small>{input.channel || kind} · {new Date(job.created_at).toLocaleString()}</small>
    </div>
    {kind === "post" && ["ready","review","blocked","escalated","approved","sent"].includes(status) &&
      <Link className="primary" href={"/studio?post=" + job.id}>{["approved","sent"].includes(status) ? "View design" : "Review"} →</Link>}
    {status === "ready" && (kind === "image" || kind === "video") && result?.asset_id &&
      <Link className="primary" href={"/studio?media=" + result.asset_id}>Open in Studio →</Link>}
    {input.brief && <p className="prose-text">{input.brief}</p>}
    {busyStates.includes(status) && <small>{status === "queued" ? "Waiting for the Python worker." : "Processing…"} This list refreshes automatically.</small>}
    {status === "uncertain" && <p className="failure">Check Instagram before publishing again. Delivery could not be confirmed.</p>}
    {job.reason && <p className="failure">{job.reason}</p>}
    {result?.classification && <small>{result.classification.intent} · {result.classification.sentiment}</small>}
    {result?.text && <blockquote>{kind==="post" && ["ready","review","blocked","escalated","approved","sent"].includes(status)
      ? <Link href={"/studio?post="+job.id}>{result.text}</Link> : result.text}</blockquote>}
    {result?.visual_brief && <small>{result.visual_brief}</small>}
    {assetId && <AssetPreview id={assetId} video={(result?.mime ?? assets?.find(a => a.id === assetId)?.mime) === "video/mp4"}/>}
    {result?.summary && <>
      <p>{result.summary}</p>
      <ul className="list-disc pl-5">{result.actions?.map((item, index) => <li key={index}>{item}</li>)}</ul>
      {!!result.topics?.length && <small>Topics · {result.topics.join(", ")}</small>}
    </>}
    {result?.suggestion && <>
      <p>{result.suggestion.description}</p><p>{result.suggestion.audience} · {result.suggestion.voice}</p>
      {onSelect && <button className="primary" onClick={() => onSelect(job)}>Use in brand form</button>}
    </>}
    {result?.strategy && <p>{result.strategy}</p>}
    {result?.posts?.map((item, i) => {
      const when = result.suggested_times?.[i];
      return <form className="subpanel stack" key={i} onSubmit={event => {
        event.preventDefault();
        const id = new FormData(event.currentTarget).get("asset_id");
        void action.run(async () => {
          await api(base + "/posts/" + i + (id ? "?asset_id=" + id : ""), "POST");
          setPromoted(prev => [...prev, i]);
        });
      }}>
        <h3>Post {i + 1} {when && " · " + new Date(when).toLocaleString()}</h3>
        <blockquote>{item.text}</blockquote><small>{item.visual_brief}</small>
        {promoted.includes(i) ? <Link href="/reviews">Open in reviews →</Link> : <>
          <AssetPicker assets={assets}/>
          <button className="primary" disabled={action.pending}>Send for review</button>
        </>}
      </form>;
    })}
    {job.scheduled_at && <small>{job.account_id ? "Instagram" : "Manual posting"} · {new Date(job.scheduled_at).toLocaleString()}</small>}
    {isDraft && status === "review" && <details>
      <summary>Approve or schedule</summary>
      <form className="stack" onSubmit={event => {
        event.preventDefault();
        const date = String(new FormData(event.currentTarget).get("date"));
        if (delivering && !window.confirm("Authorize Instagram delivery " + (date ? "at " + new Date(date).toLocaleString() : "as soon as possible") + "?")) return;
        update("approve", { delivery: delivering ? "instagram" : "manual", scheduled_at: date ? new Date(date).toISOString() : null });
      }}>
        <label>Delivery<select value={delivering ? "instagram" : "manual"} onChange={e => setDelivering(e.target.value === "instagram")}>
          <option value="manual">Manual export</option><option value="instagram">Instagram</option>
        </select></label>
        <label>Local date and time (optional)<input name="date" type="datetime-local" min={localTime(new Date().toISOString())}/></label>
        <small>{delivering ? "Requires a connected Instagram account and the delivery worker." : "You publish this yourself. A date adds the post to your calendar."}</small>
        <button className="primary" disabled={action.pending}>{delivering ? "Approve Instagram delivery" : "Approve for export"}</button>
      </form>
    </details>}
    {isDraft && editable.includes(status) && <details>
      <summary>Revise draft</summary>
      <form className="stack" onSubmit={event => {
        event.preventDefault();
        const data = new FormData(event.currentTarget);
        update("revise", { feedback: data.get("feedback"), manual_text: data.get("manual_text") || null, asset_id: data.get("asset_id") || null });
      }}>
        <label>What should change?<textarea name="feedback" required maxLength={4000}/></label>
        <label>{manualRequired ? "Your replacement text" : "Replacement text (leave blank to regenerate)"}
          <textarea name="manual_text" required={manualRequired} maxLength={kind === "reply" ? 1000 : 2200}/>
        </label>
        {kind === "post" && <AssetPicker label="Replace attachment (optional)" assets={assets}/>}
        <button className="primary" disabled={action.pending}>Submit revision</button>
      </form>
    </details>}
    <div className="actions">
      {job.approved_by && ((status === "approved" && !job.account_id) || status === "failed") &&
        <button className="primary" disabled={action.pending} onClick={() => action.run(async () => {
          const output = await api<{text: string; media?: string}>(base + "/export");
          setExported(output);
          download(new Blob([output.text], {type:"text/plain"}), kind + ".txt");
        })}>Export text</button>}
      {status === "sent" && kind === "post" && <button className="secondary" disabled={action.pending}
        onClick={() => action.run(async () => { await api(base + "/metrics", "POST"); }, "Metrics updated on the dashboard.")}>Sync Instagram metrics</button>}
      {status === "failed" && <button className="secondary" disabled={action.pending} onClick={() => update("retry")}>Retry</button>}
      {((status==="ready"&&kind==="post")||[...editable, "queued", "running"].includes(status)) && <button className="secondary danger" disabled={action.pending}
        onClick={() => { if (window.confirm("Cancel this " + kind + "?")) update("cancel"); }}>Cancel {kind}</button>}
    </div>
    {exported?.media && <a href={exported.media} target="_blank" rel="noreferrer">Open approved media</a>}
    <Feedback {...action}/>
  </article>;
}

export function DraftList({ replies = false }: { replies?: boolean }) {
  const [status, setStatus] = useState("");
  const assets = useData<Asset[]>(replies ? null : "/assets");
  return <div className="stack">
    <label>Filter by status<select value={status} onChange={event => setStatus(event.target.value)}>
      <option value="">All statuses</option>
      {["ready","review","approved","blocked","escalated","queued","running","sent","failed","uncertain","rejected","cancelled","quarantined"].map(value =>
        <option key={value}>{value}</option>)}
    </select></label>
    <Feedback {...assets}/>
    <JobList key={status} title={replies ? "Instagram messages" : "Post drafts"} status={status}
      kind={replies ? "reply" : "post"} assets={assets.data}>
      {status ? "No matches for this status." : replies ? "Comments and DMs appear here when Instagram sends a webhook." :
        <Link href="/campaigns">Draft your first post in Campaigns →</Link>}
    </JobList>
  </div>;
}
