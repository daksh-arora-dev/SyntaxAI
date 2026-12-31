"use client";

import { Section } from "@/components/section";
import { Generator } from "@/components/generator";
import { Feedback, Refresh } from "@/components/tools";
import { useBusiness, useAction, useData } from "@/lib/marketing";
import { PerformanceChart } from "./performance-chart";

type Report = {
  jobs_sampled: number; events_sampled: number; tokens: number;
  statuses: Record<string, number>; metrics: Record<string, number>;
  preferences: { style: string; observations: number; confidence: number }[];
};

function Dashboard() {
  const { api } = useBusiness();
  const report = useData<Report>("/dashboard");
  const action = useAction();
  const data = report.data;
  return <div className="stack">
    <div className="between"><h2>Recent activity</h2><Refresh reload={report.reload}/></div>
    <Feedback {...report}/>
    {data && <>
      <div className="stats">
        {Object.entries({ Jobs: data.jobs_sampled, Outcomes: data.events_sampled, Tokens: data.tokens, ...data.metrics }).map(([key, value]) =>
          <div key={key} className="panel"><small>{key}</small><strong>{value.toLocaleString()}</strong></div>)}
      </div>
      <div className="tool-columns">
        <div className="panel stack">
          <h2>Jobs by status</h2><PerformanceChart statuses={data.statuses}/>
          <small>Totals cover up to 500 recent jobs and 500 recorded outcomes.</small>
          {data.preferences.map(item => <p key={item.style}>Preferred style · {item.style} ({item.observations} decisions)</p>)}
        </div>
        <form className="panel stack" onSubmit={event => {
          event.preventDefault();
          const form = event.currentTarget;
          const values = new FormData(form);
          void action.run(async () => {
            await api("/outcomes", "POST", { source_id: crypto.randomUUID(), metric: values.get("metric"),
              value: Number(values.get("value")), observed_at: new Date().toISOString() });
            form.reset();
            report.reload();
          }, "Outcome recorded.");
        }}>
          <h2>Record an outcome</h2>
          <label>Metric<select name="metric">{["reach","likes","shares","saves","leads","orders","revenue","resolved","complaints"].map(key => <option key={key}>{key}</option>)}</select></label>
          <label>Amount to add<input required type="number" name="value" min="0" step="any"/></label>
          <button className="primary" disabled={action.pending}>Record outcome</button>
          <Feedback {...action}/>
        </form>
      </div>
    </>}
    <h2>Performance analysis</h2>
    <Generator kind="insights"/>
  </div>;
}

export default function DashboardPage() {
  return <Section slug="dashboard"><Dashboard/></Section>;
}
