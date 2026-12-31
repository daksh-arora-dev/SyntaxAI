import { type Design, type Media, type Ratio, paint, sheet, duration, seek, ratios } from "./design";

export type Format = "png" | "jpg" | "psd" | "mp4" | "txt" | "zip";

async function movie(d: Design, ratio: Ratio, media: Media, progress: (s: string) => void) {
  const { Output, Mp4OutputFormat, BufferTarget, CanvasSource, canEncodeVideo } = await import("mediabunny");
  const canvas = sheet(ratio);
  if (!(await canEncodeVideo("avc", { width: canvas.width, height: canvas.height, bitrate: 3200000 })))
    throw Error("H.264 encoding unavailable. Open Studio in Chrome or Edge with hardware acceleration.");
  const target = new BufferTarget();
  const output = new Output({ format: new Mp4OutputFormat(), target });
  const source = new CanvasSource(canvas, { codec: "avc", bitrate: 3200000 });
  output.addVideoTrack(source, { frameRate: 24 });
  const video = d.photo && media[d.photo];
  await output.start();
  try {
    const count = duration(d) * 24;
    for (let i = 0; i < count; i++) {
      if (video instanceof HTMLVideoElement) await seek(video, i / 24);
      paint(canvas, d, ratio, media, i / 24);
      await source.add(i / 24, 1 / 24);
      if (i % 6 === 0) progress("Encoding " + ratio + " · " + Math.round((100 * i) / count) + "%");
    }
    await output.finalize();
    return new Blob([target.buffer!], { type: "video/mp4" });
  } catch (error) {
    await output.cancel();
    throw error;
  }
}

export async function render(
  d: Design,
  ratio: Ratio,
  media: Media,
  format: Format,
  progress: (s: string) => void,
  project?: unknown,
  files?: () => Promise<Record<string, Uint8Array>>,
): Promise<Blob> {
  if (format === "txt") return new Blob([d.caption], { type: "text/plain" });
  if ((d.photo && !media[d.photo]) || (d.logo && !media[d.logo]))
    throw Error("Wait for the media to load or replace missing files.");
  if (format === "zip") {
    const { zipSync, strToU8 } = await import("fflate");
    const entries: Record<string, Uint8Array> = {
      "project.json": strToU8(JSON.stringify(project, null, 2)),
      "caption.txt": strToU8(d.caption),
      ...(await files?.()),
    };
    for (const view of ratios) {
      const formats: Format[] = d.kind === "image" ? ["psd", "png", "jpg"] : ["mp4", "png"];
      for (const f of formats) {
        progress("Preparing " + view + " " + f);
        entries[view + "." + f] = new Uint8Array(
          await (await render(d, view, media, f, progress)).arrayBuffer(),
        );
      }
    }
    return new Blob([new Uint8Array(zipSync(entries, { level: 0 }))], { type: "application/zip" });
  }
  if (format === "mp4") return movie(d, ratio, media, progress);
  const canvas = sheet(ratio);
  const layers: { name: string; canvas: HTMLCanvasElement }[] = [];
  const video = d.photo && media[d.photo];
  if (video instanceof HTMLVideoElement) await seek(video, 0);
  paint(canvas, d, ratio, media, 0, format === "psd" ? layers : undefined);
  if (format === "psd") {
    const { writePsd } = await import("ag-psd");
    return new Blob([writePsd({ width: canvas.width, height: canvas.height, canvas, children: layers })], {
      type: "image/vnd.adobe.photoshop",
    });
  }
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(Error("Image export failed."))),
      format === "jpg" ? "image/jpeg" : "image/png",
      0.96,
    ),
  );
}

export function download(file: Blob, name: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}
