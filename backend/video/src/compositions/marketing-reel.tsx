import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export function MarketingReel({ headline }: { headline: string }) {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 15], [0, 1], { extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{
      justifyContent: "center", backgroundColor: "#122c38", color: "white",
      padding: 96, fontFamily: "sans-serif", fontWeight: 700, fontSize: 96,
    }}>
      <div style={{ opacity }}>{headline}</div>
    </AbsoluteFill>
  );
}
