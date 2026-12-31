"use client";

import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export function PerformanceChart({ statuses }: { statuses: Record<string, number> }) {
  const data = Object.entries(statuses).map(([name, jobs]) => ({ name, jobs }));
  if (!data.length) return <p>No jobs recorded yet.</p>;
  return <ResponsiveContainer width="100%" height={Math.max(data.length * 42, 130)}>
    <BarChart layout="vertical" data={data}>
      <XAxis type="number" allowDecimals={false} stroke="#98a4bd" fontSize={12}/>
      <YAxis type="category" dataKey="name" width={100} stroke="#cbd5e1" fontSize={13}/>
      <Tooltip contentStyle={{background: "#10182b", borderColor: "#364465"}} cursor={{fill:"#ffffff08"}}/>
      <Bar dataKey="jobs" fill="#f1499f" barSize={16} radius={8}/>
    </BarChart>
  </ResponsiveContainer>;
}
