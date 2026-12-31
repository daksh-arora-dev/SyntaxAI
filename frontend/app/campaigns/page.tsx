"use client";

import { useState } from "react";
import { Section } from "@/components/section";
import { Generator } from "@/components/generator";

export default function CampaignsPage() {
  const [mode, setMode] = useState<"campaign" | "post">("campaign");
  return <Section slug="campaigns">
    <div className="tabs">
      <button aria-pressed={mode === "campaign"} onClick={() => setMode("campaign")}>Campaign plan</button>
      <button aria-pressed={mode === "post"} onClick={() => setMode("post")}>Single post</button>
    </div>
    <Generator key={mode} kind={mode}/>
  </Section>;
}
