import { AbsoluteFill, Img, interpolate, useCurrentFrame } from "remotion";

type Scene = { title: string; seconds: number };
type ReelProps = { headline: string; background: string; frames: number; scenes?: Scene[] };

export function MarketingReel({ headline, background, frames, scenes = [] }: ReelProps) {
  const frame = useCurrentFrame();
  let start = 0;
  let caption = headline;
  for (const scene of scenes) {
    caption = scene.title;
    const end = start + scene.seconds * 30;
    if (frame < end || scene === scenes[scenes.length - 1]) break;
    start = end;
  }
  const opacity = interpolate(frame - start, [0, 8], [0, 1], { extrapolateRight: "clamp" });
  const scale = interpolate(frame, [0, frames], [1, 1.08]);
  return (
    <AbsoluteFill style={{ backgroundColor: "#122c38" }}>
      {background && (
        <Img src={background} style={{
          width: "100%", height: "100%", objectFit: "cover", transform: `scale(${scale})`,
        }} />
      )}
      <AbsoluteFill style={{
        justifyContent: "center", padding: 96, color: "white", fontFamily: "sans-serif",
        fontWeight: 700, fontSize: caption.length > 80 ? 60 : 96, overflowWrap: "anywhere",
        background: background ? "linear-gradient(#0002, #000a, #0004)" : undefined,
      }}>
        <div style={{ opacity }}>{caption}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
