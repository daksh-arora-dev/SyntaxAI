"use client";

import { useRef, useState } from "react";
import { Stage, Layer, Text, Rect, Image as CanvasImage } from "react-konva";
import type Konva from "konva";
import { download, useAction, useBusiness } from "@/lib/marketing";
import { Feedback, uploadImage } from "@/components/tools";

const size = 360;
const origin = {x: 24, y: 120};

function SaveAsset({ render, label }: { render: () => Promise<Blob>; label: string }) {
  const { api } = useBusiness();
  const action = useAction();
  return <>
    <button type="button" className="secondary" disabled={action.pending} onClick={() => action.run(async () => {
      await uploadImage(api, await render(), label || "Studio graphic");
    }, "Saved to the media library.")}>Save to library</button>
    <Feedback {...action}/>
  </>;
}

export function Canvas({ canSave }: { canSave: boolean }) {
  const stage = useRef<Konva.Stage>(null);
  const [headline, setHeadline] = useState("");
  const [picture, setPicture] = useState<HTMLImageElement>();
  const [fill, setFill] = useState("#ffffff");
  const [background, setBackground] = useState("#23204b");
  const [font, setFont] = useState(35);
  const [shade, setShade] = useState(30);
  const [align, setAlign] = useState("left");
  const [position, setPosition] = useState(origin);
  const [caption, setCaption] = useState("");
  const action = useAction();
  const scale = picture ? size / Math.min(picture.width, picture.height) : 1;

  async function render() {
    if (!stage.current) throw new Error("Wait for the preview to load.");
    const blob = await stage.current.toBlob({ pixelRatio: 3, mimeType: "image/png" });
    if (!blob) throw new Error("Couldn’t render the image.");
    return blob;
  }

  return <div className="tool-columns">
    <div className="panel stack">
      <h2>Design a post</h2>
      <label>Headline<textarea maxLength={180} value={headline} onChange={event => setHeadline(event.target.value)}/></label>
      <label>Background photo<input type="file" accept="image/jpeg,image/png,image/webp" onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (!file) return;
        void action.run(async () => {
          if (file.size > 10_000_000) throw new Error("Choose an image under 10 MB.");
          const img = new Image();
          img.src = URL.createObjectURL(file);
          try {
            await img.decode();
            setPicture(img);
          } finally { URL.revokeObjectURL(img.src); }
        });
      }}/></label>
      {picture && <>
        <button className="secondary" onClick={() => setPicture(undefined)}>Remove photo</button>
        <label>Photo shading<input type="range" min={0} max={90} value={shade} onChange={e => setShade(Number(e.target.value))}/></label>
      </>}
      <div className="actions">
        <label>Text<input type="color" value={fill} onChange={e => setFill(e.target.value)}/></label>
        <label>Background<input type="color" value={background} onChange={e => setBackground(e.target.value)}/></label>
        <label>Alignment<select value={align} onChange={e => setAlign(e.target.value)}>
          <option>left</option><option>center</option><option>right</option>
        </select></label>
      </div>
      <label>Type size · {font}<input type="range" min={12} max={76} value={font} onChange={e => setFont(Number(e.target.value))}/></label>
      <button className="secondary" onClick={() => setPosition({...origin})}>Reset headline position</button>
    </div>
    <div className="stack">
      <div className="panel stack">
        <div className="artboard">
          <Stage ref={stage} width={size} height={size}>
            <Layer>
              <Rect width={size} height={size} fill={background}/>
              {picture && <>
                <CanvasImage image={picture} width={picture.width * scale} height={picture.height * scale}
                  x={(size - picture.width * scale)/2} y={(size - picture.height * scale)/2}/>
                <Rect width={size} height={size} fill="black" opacity={shade/100}/>
              </>}
              <Text {...position} draggable fontFamily="Nunito" fontStyle="bold" width={312} align={align}
                text={headline} fontSize={font} lineHeight={1.1} fill={fill}
                dragBoundFunc={point => ({x: Math.max(0, Math.min(48, point.x)), y: Math.max(0, Math.min(size - font, point.y))})}
                onDragEnd={event => setPosition(event.target.position())}/>
            </Layer>
          </Stage>
        </div>
        <small>Drag the headline to move it. The square shows the final crop.</small>
        <div className="actions">
          <button className="primary" disabled={action.pending} onClick={() => action.run(async () =>
            download(await render(), "syntaxai-post.png"))}>Download PNG</button>
          {canSave && <SaveAsset render={render} label={headline}/>}
        </div>
        <Feedback {...action}/>
      </div>
      <div className="panel stack">
        <label>Caption<textarea value={caption} onChange={e => setCaption(e.target.value)} maxLength={2200}/></label>
        <div className="between"><small>{caption.length} / 2200</small>
          <button className="secondary" disabled={!caption} onClick={() => download(new Blob([caption], {type:"text/plain"}), "caption.txt")}>Save caption</button>
        </div>
      </div>
    </div>
  </div>;
}
