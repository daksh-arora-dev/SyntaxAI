import { AbsoluteFill, Img, interpolate, useCurrentFrame } from "remotion";

type ReelProps = { headline: string; background: string; frames: number };

export function MarketingReel({ headline, background, frames }: ReelProps) {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 15], [0, 1], { extrapolateRight: "clamp" });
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
        fontWeight: 700, fontSize: headline.length > 80 ? 60 : 96, overflowWrap: "anywhere",
        background: background ? "linear-gradient(#0002, #000a, #0004)" : undefined,
      }}>
        <div style={{ opacity }}>{headline}</div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
}
