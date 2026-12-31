"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useContext } from "react";
import { sections } from "@/lib/sections";
import { BusinessContext } from "@/lib/marketing";

export function Section({ slug, children }: {
  slug: keyof typeof sections;
  children: React.ReactNode;
}) {
  const context = useContext(BusinessContext);
  const router = useRouter();
  const { title, summary } = sections[slug];
  const restricted = context?.business.role === "member" && !["brand", "studio", "settings"].includes(slug);
  return (
    <div className="tools">
      {context && <nav className="tool-nav" aria-label="Workspace tools">
        <Link href="/">Workspace</Link>
        {Object.entries(sections).map(([key, section]) =>
          <Link key={key} href={"/" + key} aria-current={key === slug ? "page" : undefined}>{section.title}</Link>)}
      </nav>}
      {context && <div className="mobile-tools">
        <select aria-label="Switch tool" value={"/" + slug} onChange={e => router.push(e.target.value)}>
          <option value="/">Workspace</option>
          {Object.entries(sections).map(([key, section]) =>
            <option key={key} value={"/" + key}>{section.title}</option>)}
        </select>
      </div>}
      <h1 className="mt-6 text-4xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-2 mb-7 text-slate-300">{context ? summary : "Design a square post and download it at 1080 × 1080."}</p>
      {restricted ? <p className="panel">Only the business owner can use {title}. You can view the brand or design a graphic in the studio.</p> : children}
    </div>
  );
}
