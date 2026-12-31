"use client";

import { useState } from "react";
import { Section } from "@/components/section";
import { Feedback } from "@/components/tools";
import { useBusiness, useData, useAction } from "@/lib/marketing";

type Memory = {id: string; category: string; content: string; expires_at: string | null};

function MemoryLibrary() {
  const { api } = useBusiness();
  const entries = useData<Memory[]>("/memory");
  const action = useAction();
  const [search, setSearch] = useState("");
  const matches = entries.data?.filter(item => (item.category + " " + item.content).toLowerCase().includes(search.toLowerCase()));
  return <div className="tool-columns">
    <form className="panel stack" onSubmit={event => {
      event.preventDefault();
      const form = event.currentTarget;
      const data = new FormData(form);
      void action.run(async () => {
        const expiry = String(data.get("expiry"));
        if (expiry && new Date(expiry).getTime() <= Date.now()) throw new Error("Choose a future expiry.");
        await api("/memory", "POST", { content: data.get("content"), category: data.get("category"),
          expires_at: expiry ? new Date(expiry).toISOString() : null });
        form.reset();
        setSearch("");
        entries.reload();
      }, "Saved to memory.");
    }}>
      <h2>Add a memory</h2>
      <label>Category<select name="category">{["brand","audience","community","performance","decision"].map(c => <option key={c}>{c}</option>)}</select></label>
      <label>What should future drafts take into account?<textarea name="content" required rows={5} maxLength={4000}/></label>
      <label>Expires (optional)<input type="datetime-local" name="expiry"/></label>
      <button className="primary" disabled={action.pending}>Save memory</button><Feedback {...action}/>
    </form>
    <div className="stack">
      <label>Search memory<input type="search" value={search} onChange={e => setSearch(e.target.value)}/></label>
      <Feedback {...entries}/>
      {matches?.length === 0 && <div className="panel empty">{search ? "No matches." : "No saved memories yet."}</div>}
      {matches?.map(item => <article className="panel stack" key={item.id}>
        <div className="between">
          <span className="status">{item.category}</span>
          <button className="secondary danger" disabled={action.pending} onClick={() => {
            if (window.confirm("Delete this memory?")) void action.run(async () => {
              await api("/memory/" + item.id, "DELETE"); entries.reload();
            }, "Memory removed.");
          }}>Delete</button>
        </div>
        <p className="prose-text">{item.content}</p>
        {item.expires_at && <small>Expiry · {new Date(item.expires_at).toLocaleString()}</small>}
      </article>)}
    </div>
  </div>;
}

export default function MemoryPage() {
  return <Section slug="memory"><MemoryLibrary/></Section>;
}
