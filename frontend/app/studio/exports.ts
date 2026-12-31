import {
  type Design,
  type Media,
  type Ratio,
  paint,
  sheet,
  duration,
  seek,
  ratios,
  sourceFrame,
} from "./design";

export type Format = "png" | "jpg" | "psd" | "mp4" | "webp" | "mov" | "gif" | "txt" | "zip";

async function movie(d: Design, ratio: Ratio, media: Media, progress: (s: string) => void, mov = false) {
  const { Output, MovOutputFormat, Mp4OutputFormat, BufferTarget, CanvasSource, canEncodeVideo } =
    await import("mediabunny");
  const canvas = sheet(ratio);
  if (!(await canEncodeVideo("avc", { width: canvas.width, height: canvas.height, bitrate: 3200000 })))
    throw Error("H.264 encoding unavailable. Open Studio in Chrome or Edge with hardware acceleration.");
  const target = new BufferTarget();
  const output = new Output({ format: mov ? new MovOutputFormat() : new Mp4OutputFormat(), target });
  const source = new CanvasSource(canvas, { codec: "avc", bitrate: 3200000 });
  output.addVideoTrack(source, { frameRate: 24 });

  await output.start();
  try {
    const count = duration(d) * 24;
    for (let i = 0; i < count; i++) {
      const frame = sourceFrame(d, i / 24, media);
      if (frame.video) await seek(frame.video, frame.time);
      paint(canvas, d, ratio, media, i / 24);
      await source.add(i / 24, 1 / 24);
      if (i % 6 === 0) progress("Encoding " + ratio + " · " + Math.round((100 * i) / count) + "%");
    }
    await output.finalize();
    return new Blob([target.buffer!], { type: mov ? "video/quicktime" : "video/mp4" });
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
  quality = 0.96,
  factor = 1,
  time = 0,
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
  if (format === "gif") {
    const { GIFEncoder, quantize, applyPalette } = await import("gifenc");
    const canvas = sheet(ratio),
      scale = 420 / Math.max(canvas.width, canvas.height);
    canvas.width = Math.round(canvas.width * scale);
    canvas.height = Math.round(canvas.height * scale);
    const ctx = canvas.getContext("2d", { willReadFrequently: true })!;
    const gif = GIFEncoder();
    for (let i = 0; i < duration(d) * 8; i++) {
      const frame = sourceFrame(d, i / 8, media);
      if (frame.video) await seek(frame.video, frame.time);
      paint(canvas, d, ratio, media, i / 8);
      const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      const palette = quantize(data, 128);
      gif.writeFrame(applyPalette(data, palette), canvas.width, canvas.height, { palette, delay: 125 });
      if (i % 4 === 0) {
        progress("GIF frame " + (i + 1) + " of " + duration(d) * 8);
        await new Promise((r) => setTimeout(r, 0));
      }
    }
    gif.finish();
    return new Blob([new Uint8Array(gif.bytes())], { type: "image/gif" });
  }
  if (format === "mp4" || format === "mov") return movie(d, ratio, media, progress, format === "mov");
  const canvas = sheet(ratio);
  canvas.width *= factor;
  canvas.height *= factor;
  const layers: { name: string; canvas: HTMLCanvasElement }[] = [];
  const frame = sourceFrame(d, time, media);
  if (frame.video) await seek(frame.video, frame.time);
  paint(canvas, d, ratio, media, time, format === "psd" ? layers : undefined);
  if (format === "psd") {
    const { writePsd } = await import("ag-psd");
    return new Blob([writePsd({ width: canvas.width, height: canvas.height, canvas, children: layers })], {
      type: "image/vnd.adobe.photoshop",
    });
  }
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(Error("Image export failed."))),
      format === "jpg" ? "image/jpeg" : format === "webp" ? "image/webp" : "image/png",
      quality,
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
