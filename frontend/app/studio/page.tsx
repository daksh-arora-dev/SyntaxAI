"use client";

import dynamic from "next/dynamic";
import { useContext, useState } from "react";
import { Section } from "@/components/section";
import { BusinessContext } from "@/lib/marketing";
import { Generator } from "@/components/generator";

const Canvas = dynamic(() => import("./canvas").then(mod => mod.Canvas), {
  ssr: false, loading: () => <p role="status">Opening editor…</p>,
});

export default function StudioPage() {
  const context = useContext(BusinessContext);
  const canSave = context?.business.role === "owner";
  const [tool, setTool] = useState<"design" | "image" | "video">("design");

  return <Section slug="studio">
    {canSave && <div className="tabs">
      <button aria-pressed={tool === "design"} onClick={() => setTool("design")}>Editor</button>
      <button aria-pressed={tool === "image"} onClick={() => setTool("image")}>Generate image</button>
      <button aria-pressed={tool === "video"} onClick={() => setTool("video")}>Render reel</button>
    </div>}
    <div hidden={tool !== "design"}><Canvas canSave={canSave}/></div>
    {canSave && tool !== "design" && <Generator key={tool} kind={tool}/>}
  </Section>;
}
