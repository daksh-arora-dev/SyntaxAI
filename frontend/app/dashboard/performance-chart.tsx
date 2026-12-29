"use client";

import { Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

type Sample = { date: string; reach: number };

export function PerformanceChart({ data }: { data: Sample[] }) {
  if (!data.length) return <p>No reach data available.</p>;
  return (
    <ResponsiveContainer width="100%" height={280}>
      <LineChart data={data}>
        <XAxis dataKey="date" />
        <YAxis />
        <Tooltip />
        <Line dataKey="reach" stroke="#ff268e" />
      </LineChart>
    </ResponsiveContainer>
  );
}
