"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import { Section } from "@/components/section";

const Canvas = dynamic(() => import("./canvas").then((mod) => mod.Canvas), { ssr: false });

export default function StudioPage() {
  const [headline, setHeadline] = useState("Your headline");
  return (
    <Section slug="studio">
      <div className="flex flex-wrap items-start gap-6">
        <label className="grid gap-2 text-sm font-medium">
          Headline
          <input className="rounded-lg border border-border bg-background p-3"
            value={headline} onChange={(event) => setHeadline(event.target.value)} />
        </label>
        <div className="max-w-full overflow-auto border border-border">
          <Canvas headline={headline} />
        </div>
      </div>
    </Section>
  );
}
