"use client";

import Link from "next/link";
import { useState } from "react";
import { getHealth } from "@/lib/api";
import { useAction, useBusiness, useData, type Profile } from "@/lib/marketing";
import { Section } from "@/components/section";
import { Feedback } from "@/components/tools";

export default function SettingsPage() {
  const { api, owner, business } = useBusiness();
  const profile = useData<Profile>("/brand");
  const health = useAction();
  const save = useAction();
  const [connected, setConnected] = useState(false);
  return <Section slug="settings">
    <div className="tool-columns">
      <div className="stack">
        <Feedback {...profile}/>
        {profile.data === null && <div className="panel"><Link href="/brand">Create a brand profile to set publishing rules →</Link></div>}
        {profile.data && <form className="panel stack" onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          void save.run(async () => {
            const latest = await api<Profile>("/brand");
            if (!latest || latest.revision !== profile.data?.revision) {
              profile.reload();
              throw new Error("The brand changed. Review the latest settings and retry.");
            }
            await api("/brand", "PUT", { ...latest.data, paused: data.has("paused"),
              private_message_days: Number(data.get("days")) || null });
            profile.reload();
          }, "Publishing settings saved.");
        }}>
          <h2>Publishing and privacy</h2>
          <fieldset key={profile.data.revision} className="stack" disabled={!owner || save.pending}>
            <label className="check"><input name="paused" type="checkbox" defaultChecked={profile.data.data.paused}/> Pause publishing</label>
            <label>Delete private messages after (days)<input name="days" type="number" min="1" defaultValue={profile.data.data.private_message_days ?? ""}/></label>
            <small>Leave blank to keep messages. The worker checks expiry hourly. Saving these changes invalidates pending approvals.</small>
            {owner && <button className="primary">Save settings</button>}
          </fieldset>
          <Feedback {...save}/>
        </form>}
      </div>
      <div className="panel stack">
        <h2>{business.name}</h2><p>Your role · {business.role}</p>
        <small>Business ID for Instagram setup</small><code>{business.id}</code>
        <p>Local scheduling time zone · {Intl.DateTimeFormat().resolvedOptions().timeZone}</p>
        <button className="secondary" disabled={health.pending} onClick={() => health.run(async () => {
          setConnected(false);
          if ((await getHealth()).status !== "ok") throw new Error("Unexpected server response.");
          setConnected(true);
        })}>Check API connection</button>
        {connected && <p>FastAPI is reachable.</p>}<Feedback {...health}/>
      </div>
    </div>
  </Section>;
}
