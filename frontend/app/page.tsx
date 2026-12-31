import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { sections } from "@/lib/sections";

export default function Home() {
  return (
    <>
      <h1 className="workspace-title text-4xl font-semibold tracking-tight">Workspace</h1>
      <div className="quick-actions">
        <Link href="/brand">Set up brand</Link><Link href="/campaigns">Create a campaign</Link>
        <Link href="/studio">Design a post</Link><Link href="/reviews">Review drafts</Link>
      </div>
      <nav className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(sections).map(([slug, section]) => (
          <Link key={slug} href={`/${slug}`} className="workspace-card">
            <section.icon className="mb-6 size-6 text-primary" />
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{section.title}</h2>
              <ArrowUpRight className="size-4" />
            </div>
            <p className="mt-2 text-sm leading-6 text-slate-300">{section.summary}</p>
          </Link>
        ))}
      </nav>
    </>
  );
}
