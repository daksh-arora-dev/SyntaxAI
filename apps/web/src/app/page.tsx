import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { sections } from "@/lib/sections";

export default function Home() {
  return (
    <>
      <h1 className="mb-8 text-4xl font-semibold tracking-tight">Workspace</h1>
      <nav className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(sections).map(([slug, section]) => (
          <Link key={slug} href={`/${slug}`}
            className="rounded-lg border border-border bg-white p-6 transition hover:border-primary">
            <section.icon className="mb-6 size-6 text-primary" />
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{section.title}</h2>
              <ArrowUpRight className="size-4" />
            </div>
            <p className="mt-2 text-sm leading-6 text-slate-600">{section.summary}</p>
          </Link>
        ))}
      </nav>
    </>
  );
}
