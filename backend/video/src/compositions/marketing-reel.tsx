import { AbsoluteFill, Img, OffthreadVideo, Sequence, interpolate, staticFile, useCurrentFrame } from "remotion";

type Scene = { title: string; seconds: number; file?: string };
type Cue = { start: number; end: number; text: string };
type ReelProps = {
  headline: string; background: string; frames: number; scenes?: Scene[];
  orientation?: "portrait" | "landscape" | "square"; captions?: Cue[];
};

export function MarketingReel({ headline, background, frames, scenes = [], captions = [] }: ReelProps) {
  const frame = useCurrentFrame();
  const shots = scenes.length ? scenes : [{ title: headline, seconds: frames / 30, file: "" }];
  const cue = captions.find(({start, end}) => frame >= start && frame < end);
  const style = { width: "100%", height: "100%", objectFit: "cover" as const };
  let start = 0;
  return (
    <AbsoluteFill style={{ backgroundColor: "#122c38", color: "white", fontFamily: "sans-serif" }}>
      {shots.map((scene, i) => {
        const from = start;
        start += scene.seconds * 30;
        const duration = i === shots.length - 1 ? frames - from : scene.seconds * 30;
        const file = scene.file || background;
        const opacity = interpolate(frame - from, [0, 8], [0, 1], { extrapolateRight: "clamp" });
        return <Sequence key={i} from={from} durationInFrames={duration}>
          {file && (file.endsWith(".mp4")
            ? <OffthreadVideo muted src={staticFile(file)} style={style} />
            : <Img src={staticFile(file)} style={style} />)}
          <AbsoluteFill style={{ justifyContent: "center", padding: 96, fontWeight: 700,
            fontSize: scene.title.length > 80 ? 60 : 96, overflowWrap: "anywhere", background: "#0005" }}>
            <div style={{opacity}}>{scene.title}</div>
          </AbsoluteFill>
        </Sequence>;
      })}
      {cue && <div style={{position: "absolute", bottom: "17%", left: "10%", right: "10%",
        textAlign: "center", backgroundColor: "#000c", fontSize: 44, padding: 18}}>{cue.text}</div>}
    </AbsoluteFill>
  );
}
