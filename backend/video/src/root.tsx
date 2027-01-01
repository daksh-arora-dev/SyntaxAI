import { Composition } from "remotion";
import { MarketingReel } from "./compositions/marketing-reel";

export function VideoRoot() {
  return (
    <Composition
      id="MarketingReel"
      component={MarketingReel}
      width={1080}
      height={1920}
      fps={30}
      durationInFrames={150}
      defaultProps={{ headline: "Your headline", background: "", frames: 150 }}
      calculateMetadata={({ props }) => ({ durationInFrames: props.frames,
        width: props.orientation === "landscape" ? 1920 : 1080,
        height: props.orientation === "portrait" || !props.orientation ? 1920 : 1080 })}
    />
  );
}
