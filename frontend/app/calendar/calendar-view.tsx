"use client";

import { useCallback, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import type { DatesSetArg } from "@fullcalendar/core";
import { JobCard } from "@/components/jobs";
import { Feedback, Refresh } from "@/components/tools";
import { useData, type Job, type Asset } from "@/lib/marketing";

export function CalendarView() {
  const initialDate = useSearchParams().get("date");
  const [path, setPath] = useState<string | null>(null);
  const [selected, setSelected] = useState("");
  const range = useCallback(({ start, end }: DatesSetArg) => {
    setPath("/calendar?" + new URLSearchParams({ start: start.toISOString(), end: end.toISOString() }));
  }, []);
  const jobs = useData<Job[]>(path, true);
  const assets = useData<Asset[]>("/assets");
  const posts = jobs.data ?? [];
  const router = useRouter();
  function open(id: string) {
    const job = posts.find((j) => j.id === id);
    if (job && ["ready", "review", "blocked", "escalated"].includes(job.status))
      router.push("/studio?post=" + id);
    else setSelected(id);
  }
  const current = posts.find((job) => job.id === selected);
  return (
    <div className="stack">
      <div className="between">
        <Link href="/reviews">Schedule a reviewed post →</Link>
        <Refresh reload={jobs.reload} />
      </div>
      <Feedback {...jobs} />
      <div className="calendar rounded-lg border border-border p-4">
        <FullCalendar
          key={initialDate || "today"}
          plugins={[dayGridPlugin, interactionPlugin]}
          initialView="dayGridMonth"
          initialDate={
            initialDate && /^\d{4}-\d{2}-\d{2}$/.test(initialDate) && !isNaN(Date.parse(initialDate))
              ? initialDate
              : undefined
          }
          datesSet={range}
          height="auto"
          eventClick={(info) => open(info.event.id)}
          events={posts
            .filter((job) => job.scheduled_at)
            .map((job) => ({
              id: job.id,
              start: job.scheduled_at!,
              title:
                (["ready", "review", "blocked", "escalated"].includes(job.status) ? "Review · " : "") +
                (job.result?.text || job.input.brief || job.status),
              backgroundColor: job.status === "failed" ? "#9b3158" : "#4a5c9f",
              borderColor: "transparent",
            }))}
        />
      </div>
      {current && (
        <JobCard key={current.id + current.status} job={current} refresh={jobs.reload} assets={assets.data} />
      )}
      {jobs.data?.length === 0 && <p>No posts for these dates.</p>}
      {posts.map((post) => (
        <button className="calendar-post" key={post.id} onClick={() => open(post.id)}>
          <small>
            {post.scheduled_at && new Date(post.scheduled_at).toLocaleString()} ·{" "}
            {["ready", "review", "blocked", "escalated"].includes(post.status) ? "Review →" : post.status}
          </small>
          <span>{post.result?.text || post.input.brief}</span>
        </button>
      ))}
    </div>
  );
}
