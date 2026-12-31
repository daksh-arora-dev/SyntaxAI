import { useEffect, useState } from "react";
import { type Editor, names } from "./editor";
import { ratios, dimensions, type Ratio, type Design, duration } from "./design";
import { download, render, type Format } from "./exports";
import { caption as postCaption } from "./publishing";
import { Modal } from "./panels";

async function docx(text: string) {
  const { zipSync, strToU8 } = await import("fflate");
  const word = "http://schemas.openxmlformats.org/wordprocessingml/2006/main";
  const xml = text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .split("\n")
    .map((s) => '<w:p><w:r><w:t xml:space="preserve">' + s + "</w:t></w:r></w:p>")
    .join("");
  return new Blob(
    [
      new Uint8Array(
        zipSync({
          "[Content_Types].xml": strToU8(
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
          ),
          "_rels/.rels": strToU8(
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
          ),
          "word/document.xml": strToU8(
            '<w:document xmlns:w="' + word + '"><w:body>' + xml + "</w:body></w:document>",
          ),
        }),
      ),
    ],
    { type: "application/vnd.openxmlformats-officedocument.wordprocessingml.document" },
  );
}
function subtitles(d: Design) {
  let t = 0;
  const stamp = (n: number) => new Date(n * 1000).toISOString().slice(11, 23).replace(".", ",");
  return d.scenes
    .map((v, i) => [i + 1, stamp(t) + " --> " + stamp((t += v.seconds)), v.title, ""].join("\n"))
    .join("\n");
}
export function ExportDialog({ e }: { e: Editor }) {
  const { mode, item, d, movie, s } = e;
  const text = mode === "Social post" || mode === "Text post",
    slides = mode === "Carousel" ? item.slides : [d];
  const caption = postCaption(e);
  const [supported, support] = useState(false);
  useEffect(() => {
    if (movie)
      import("mediabunny").then(async (m) => {
        const [width, height] = dimensions[item.ratio];
        support(await m.canEncodeVideo("avc", { width, height, bitrate: 3200000 }));
      });
  }, [movie]);
  const formats = text
    ? ["txt", "md", "docx", "copy"]
    : movie
      ? [
          ...(supported ? ["mp4", "mov"] : []),
          "gif",
          "png",
          ...(d.scenes.some((v) => v.title) ? ["srt"] : []),
        ]
      : [
          "png",
          "jpg",
          "webp",
          "pdf",
          ...(slides.every((v) => v.headline || v.detail || v.photo || v.logo || v.cta) ? ["psd"] : []),
        ];
  const [format, choose] = useState(formats[0]),
    [name, rename] = useState(e.project.title),
    [views, setViews] = useState([item.ratio]),
    [selected, pick] = useState(slides.map((_, i) => i));
  const [quality, q] = useState(92),
    [size, scale] = useState(1);
  const [progress, step] = useState(""),
    [error, fail] = useState("");
  const raster = ["jpg", "webp", "png", "pdf"].includes(format);
  const waiting = (!text && format !== "srt") && selected.some(i => {
    const slide = slides[i];
    return [slide.photo, slide.logo, ...slide.scenes.map(c => c.photo)].some(id => id && !s.media[id]);
  });
  const estimate = text
    ? caption.length * 2
    : movie && !raster
      ? duration(d) * 400000
      : views.reduce((v, r) => v + dimensions[r][0] * dimensions[r][1], 0) *
        selected.length *
        (raster ? size * size : 1) *
        (format === "psd" ? 7 : format === "jpg" ? 0.35 : 1.4);
  async function saveAsset() {
    step("Saving to library…");
    fail("");
    e.play(false);
    try {
      const f = movie ? "mp4" : "jpg";
      const file = await render(d, item.ratio, s.media, f, step);
      const asset = await s.upload(file, name + "." + f);
      s.setLibrary((prev) => [asset, ...prev]);
      e.open("");
      e.tell("Saved to media library");
    } catch (err) {
      fail(err instanceof Error ? err.message : "Upload failed");
    } finally {
      step("");
    }
  }
  async function start() {
    const base = name.trim().replace(/[\\/:*?"<>|]/g, "-");
    fail("");
    step("Preparing files…");
    e.play(false);
    try {
      if (format === "copy") {
        await e.copy(caption);
        e.open("");
        return;
      }
      if (text && format !== "zip") {
        download(
          format === "docx"
            ? await docx(caption)
            : new Blob([format === "md" && mode === "Text post" ? item.writing : caption], {
                type: "text/plain",
              }),
          base + "." + format,
        );
        return;
      }
      if (format === "srt") {
        download(new Blob([subtitles(d)], { type: "text/plain" }), base + ".srt");
        return;
      }
      const entries: Record<string, Blob> = {};
      if (format === "zip") {
        entries["manifest.json"] = new Blob([JSON.stringify(e.project, null, 2)]);
        const ids = new Set<string>();
        for (const [kind, t] of Object.entries(e.project.tracks)) {
          const a = t.versions[t.index].item;
          entries[kind + "/caption.txt"] = new Blob([kind === "Text post" ? a.writing : a.design.caption]);
          for (const v of [a.design, ...a.slides, ...a.variants, ...a.clips]) {
            if (v.photo) ids.add(v.photo);
            if ("logo" in v && v.logo) ids.add(v.logo);
          }
          a.refs.forEach((id) => ids.add(id));
        }
        for (const id of ids) {
          step("Fetching asset " + id.slice(0, 6));
          const res = await fetch(await s.assetURL(id));
          if (!res.ok) throw Error("Cannot include source file " + id);
          const blob = await res.blob();
          entries["assets/" + id + "." + (blob.type.split("/")[1] || "bin")] = blob;
        }
      }
      const pdf = format === "pdf" ? await (await import("pdf-lib")).PDFDocument.create() : null;
      if (!text)
        for (const i of selected)
          for (const r of views) {
            step("Rendering " + (i + 1) + " · " + names[r]);
            const f =
              format === "zip" ? (movie && supported ? "mp4" : "png") : format === "pdf" ? "png" : format;
            const out = await render(
              slides[i],
              r,
              s.media,
              f as Format,
              step,
              undefined,
              quality / 100,
              raster ? size : 1,
              item.cover,
            );
            if (pdf) {
              const img = await pdf.embedPng(await out.arrayBuffer());
              const page = pdf.addPage([img.width, img.height]);
              page.drawImage(img, { x: 0, y: 0, width: img.width, height: img.height });
            } else entries[base + "-" + (i + 1) + "-" + r + "." + f] = out;
          }
      if (pdf) {
        download(new Blob([new Uint8Array(await pdf.save())], { type: "application/pdf" }), base + ".pdf");
        return;
      }
      if (Object.keys(entries).length === 1 && format !== "zip") {
        download(Object.values(entries)[0], base + "." + format);
        return;
      }
      const { zipSync } = await import("fflate");
      const files: Record<string, Uint8Array> = {};
      for (const [key, v] of Object.entries(entries)) files[key] = new Uint8Array(await v.arrayBuffer());
      download(
        new Blob([new Uint8Array(zipSync(files, { level: 0 }))], { type: "application/zip" }),
        base + ".zip",
      );
    } catch (err) {
      fail(err instanceof Error ? err.message : "Export failed");
    } finally {
      step("");
    }
  }
  return (
    <Modal title={"Export " + mode.toLowerCase()} close={() => e.open("")}>
      <label>
        File name
        <input value={name} onChange={(x) => rename(x.target.value)} />
      </label>
      <div className="tools-row">
        {[...formats, "zip"].map((v) => (
          <button className="boxed" aria-pressed={format === v} key={v} onClick={() => choose(v)}>
            {v === "zip" ? "Campaign ZIP" : v === "png" && movie ? "Still PNG" : v.toUpperCase()}
          </button>
        ))}
      </div>
      {movie && (
        <small>
          Video exports are silent. GIF uses a 420 px long edge at 8 fps. Still PNG uses the chosen cover
          frame.
        </small>
      )}
      {format === "psd" && <small>Separate raster layers for each design element.</small>}
      {format === "zip" && <small>Project manifest, original assets, captions and current selection.</small>}
      {!text && format !== "srt" && (
        <div className="tools-row">
          {ratios.map((r) => (
            <button
              className="boxed"
              key={r}
              aria-pressed={views.includes(r)}
              onClick={() => setViews(views.includes(r) ? views.filter((v) => v !== r) : [...views, r])}
            >
              {names[r]}
            </button>
          ))}
        </div>
      )}
      {slides.length > 1 && (
        <div className="tools-row">
          {slides.map((_, i) => (
            <button
              key={i}
              aria-pressed={selected.includes(i)}
              onClick={() =>
                pick(
                  selected.includes(i)
                    ? selected.filter((v) => v !== i)
                    : [...selected, i].sort((a, b) => a - b),
                )
              }
            >
              Slide {i + 1}
            </button>
          ))}
        </div>
      )}
      {raster && (
        <label>
          Output size
          <select value={size} onChange={(x) => scale(+x.target.value)}>
            {[0.5, 1, 2].map((n) => (
              <option key={n} value={n}>
                {n * 100}% · {views.map((r) => dimensions[r].map((x) => n * x).join(" × ")).join(", ")}
              </option>
            ))}
          </select>
        </label>
      )}
      {["jpg", "webp"].includes(format) && (
        <label>
          Quality · {quality}%
          <input type="range" min={30} value={quality} onChange={(x) => q(+x.target.value)} />
        </label>
      )}
      {s.owner && !text && (!movie || supported) && (
        <button className="boxed" disabled={!!progress || waiting || s.busy} onClick={saveAsset}>
          Save current {movie ? "MP4" : "JPG"} to library
        </button>
      )}
      {waiting && <small>{s.error || "Waiting for media to load…"}</small>}
      {error && <p role="alert">{error}</p>}
      <div className="spread">
        <small>
          {progress ||
            "Estimated output · " +
              (estimate < 100000
                ? Math.ceil(estimate / 1000) + " KB"
                : (estimate / 1000000).toFixed(1) + " MB")}
        </small>
        <button
          className="primary"
          disabled={!name.trim() || !views.length || !selected.length || !!progress || waiting || s.busy}
          onClick={start}
        >
          {format === "copy" ? "Copy to clipboard" : "Download"}
        </button>
      </div>
    </Modal>
  );
}
