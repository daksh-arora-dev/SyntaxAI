import Link from "next/link";
import { sections } from "@/lib/sections";

export function Section({ slug, children }: {
  slug: keyof typeof sections;
  children?: React.ReactNode;
}) {
  const { title, summary } = sections[slug];
  return (
    <>
      <Link href="/" className="text-sm text-primary hover:underline">← Workspace</Link>
      <h1 className="mt-6 text-4xl font-semibold tracking-tight">{title}</h1>
      <p className="mt-3 mb-8 text-slate-600">{summary}</p>
      {children ?? <p className="border-t border-border py-6 text-sm">This section is in development.</p>}
    </>
  );
}
