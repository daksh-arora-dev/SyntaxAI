import { useEffect, useRef, useState, type ReactNode } from "react";
import { X, Search, Check, PanelLeft, PanelRight, Maximize2, ChevronDown, Command } from "lucide-react";
import { type Editor, formats, names, platforms } from "./editor";
import { ratios } from "./design";

export function Modal({
  title,
  close,
  children,
  wide = false,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    el.querySelector<HTMLElement>("[data-first]")?.focus();
    return () => el.close();
  }, []);
  return (
    <dialog
      className={wide ? "wide" : ""}
      ref={ref}
      onCancel={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <div className="dialog-body">
        <header>
          <h2>{title}</h2>
          <button title="Close · Esc" aria-label="Close" onClick={close}>
            <X />
          </button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
export function Split({ e, side }: { e: Editor; side: "left" | "right" }) {
  const drag = useRef({ x: 0, value: 0 });
  const left = side === "left",
    min = left ? 320 : 240,
    max = left ? 640 : 400;
  function set(x: number) {
    e.arrange({ [side]: Math.round(Math.max(min, Math.min(x, max))) });
  }
  return (
    <div
      className={"split " + side}
      role="separator"
      aria-label={left ? "Resize conversation" : "Resize properties"}
      tabIndex={0}
      aria-orientation="vertical"
      aria-valuenow={e.layout[side]}
      aria-valuemin={min}
      aria-valuemax={max}
      onPointerDown={(ev) => {
        ev.currentTarget.setPointerCapture(ev.pointerId);
        drag.current = { x: ev.clientX, value: e.layout[side] };
      }}
      onPointerMove={(ev) => {
        if (ev.currentTarget.hasPointerCapture(ev.pointerId))
          set(drag.current.value + (ev.clientX - drag.current.x) * (left ? 1 : -1));
      }}
      onDoubleClick={() => set(left ? 400 : 280)}
      onKeyDown={(ev) => {
        if (["ArrowRight", "ArrowLeft"].includes(ev.key))
          set(e.layout[side] + (ev.key === "ArrowRight" ? 16 : -16) * (left ? 1 : -1));
      }}
    />
  );
}
type Entry = [string, () => void, string?, boolean?];
export function Menus({ e, action }: { e: Editor; action: (name: string) => void }) {
  const [menu, set] = useState(""),
    [query, filter] = useState("");
  const ref = useRef<HTMLElement>(null);
  const { toggle, layout, arrange, open, scale, go } = e;
  const list = (labels: string[]): Entry[] => labels.map((label) => [label, () => action(label)]);
  const groups: Record<string, Entry[]> = {
    File: [
      ...list(["New", "Open", "Duplicate", "Rename", "Version history", "Import assets", "Save", "Export"]),
    ],
    Edit: [
      ["Undo", () => go(e.versions[e.index].parent), "Ctrl Z"],
      ["Redo", () => go(e.redo), "Ctrl Shift Z"],
      ...list(["Cut", "Copy", "Paste", "Copy as image", "Copy caption", "Copy prompt", "Find in text"]),
    ],
    View: [
      ["Conversation", () => toggle("chat"), "Ctrl B", layout.chat],
      ["Properties", () => toggle("properties"), "Ctrl Shift P", layout.properties],
      ["Focus mode", () => e.maximize(!e.focus), "Shift F", e.focus],
      ...list(["Fullscreen", "Presentation mode"]),
      ["Zoom in", () => scale(Math.min(e.zoom + 0.2, 6)), "+"],
      ["Zoom out", () => scale(Math.max(0.1, e.zoom - 0.2)), "−"],
      ["Fit", () => scale(1), "Shift 1"],
      ...list(["100%"]),
      ...ratios.map(
        (r): Entry => [
          names[r],
          () => {
            e.commit({ ratio: r }, "Resize");
            e.display("Single");
          },
          "",
          e.item.ratio === r,
        ],
      ),
      ...["Single", "Together", "Side by side", "Overlay"].map(
        (v): Entry => [v, () => e.display(v), "", e.view === v],
      ),
      ...[...platforms, "Instagram grid"].map(
        (v): Entry => [v + " preview", () => e.preview(e.platform === v ? "" : v), "", v === e.platform],
      ),
      ...(["safe", "grid", "rulers"] as const).map(
        (v): Entry => [
          v === "safe" ? "Safe zones" : v === "grid" ? "Grid" : "Rulers",
          () => arrange({ [v]: !layout[v] }),
          "",
          layout[v],
        ],
      ),
      ...["Canvas", "Checkerboard", "Dark", "Light"].map(
        (v): Entry => [v + " backdrop", () => arrange({ backdrop: v }), "", layout.backdrop === v],
      ),
      [
        "Light theme",
        () => arrange({ theme: layout.theme === "dark" ? "light" : "dark" }),
        "",
        layout.theme === "light",
      ],
      ["Reset layout", e.reset],
    ],
    Create: [
      ...formats.map((v): Entry => ["New " + v.toLowerCase(), () => action("New:" + v)]),
      ...list(["Repurpose", "Resize for all platforms", "Make variants"]),
      ...(e.s.owner ? list(["Generate image", "Narrated reel"]) : []),
    ],
    Review: list([
      "Comments",
      "Approval status",
      "Spelling",
      "Caption length",
      "Brand consistency",
      "Unsupported claims",
      "Accessibility",
    ]),
    Help: list(["Shortcuts", "Command palette", "Prompt examples"]),
  };
  useEffect(() => {
    function outside(ev: PointerEvent) {
      if (!ref.current?.contains(ev.target as Node)) set("");
    }
    function keys(ev: KeyboardEvent) {
      if (ev.key === "Escape") {
        set("");
        if (!e.dialog) {
          e.reveal("");
          e.maximize(false);
          e.preview("");
        }
      }
      if (e.dialog) return;
      if ((ev.ctrlKey || ev.metaKey) && ev.shiftKey && ev.key.toLowerCase() === "p") {
        ev.preventDefault();
        toggle("properties");
        return;
      }
      const mod = ev.ctrlKey || ev.metaKey;
      if (mod && ["k", "s", "b"].includes(ev.key.toLowerCase())) {
        ev.preventDefault();
        if (ev.key === "b") toggle("chat");
        else action(ev.key === "s" ? "Save" : "Command palette");
        return;
      }
      if ((ev.target as Element).closest("input,textarea,select,[contenteditable]")) return;
      if (mod && ev.key.toLowerCase() === "z") {
        ev.preventDefault();
        go(ev.shiftKey ? e.redo : e.versions[e.index].parent);
      }
      if (mod && ["c", "x", "v"].includes(ev.key) && !window.getSelection()?.toString()) {
        ev.preventDefault();
        action(ev.key === "c" ? "Copy" : ev.key === "v" ? "Paste" : "Cut");
      }
      if (ev.shiftKey && ev.code === "Digit1") scale(1);
      if (ev.shiftKey && ev.code === "KeyF") e.maximize(!e.focus);
      if (ev.key === "+" || ev.key === "=") scale(Math.min(e.zoom + 0.2, 6));
      if (ev.key === "-") scale(Math.max(0.1, e.zoom - 0.2));
      if (ev.code === "Space" && e.movie && !(ev.target as Element).closest("button")) {
        ev.preventDefault();
        e.play(!e.playing);
      }
    }
    document.addEventListener("pointerdown", outside);
    window.addEventListener("keydown", keys);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("keydown", keys);
    };
  });
  function entry([label, fn, key, active]: Entry) {
    return (
      <button
        key={label}
        onClick={() => {
          set("");
          open("");
          filter("");
          fn();
        }}
      >
        <span>{label}</span>
        {active ? <Check /> : <kbd>{key}</kbd>}
      </button>
    );
  }
  return (
    <>
      <nav
        ref={ref}
        onKeyDown={(ev) => {
          if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            const options = Array.from(ref.current!.querySelectorAll<HTMLButtonElement>(".menu button"));
            options[
              (options.indexOf(ev.target as HTMLButtonElement) +
                (ev.key === "ArrowDown" ? 1 : -1) +
                options.length) %
                options.length
            ]?.focus();
          }
        }}
      >
        {Object.keys(groups).map((name) => (
          <div key={name}>
            <button
              aria-expanded={menu === name}
              onMouseEnter={() => menu && set(name)}
              onClick={() => set(menu === name ? "" : name)}
            >
              {name}
            </button>
            {menu === name && <div className="menu">{groups[name].map(entry)}</div>}
          </div>
        ))}
      </nav>
      {e.dialog === "Command palette" && (
        <Modal title="Command palette" close={() => open("")}>
          <input
            data-first
            placeholder="Search commands"
            value={query}
            onChange={(ev) => filter(ev.target.value)}
            onKeyDown={(ev) => {
              if (ev.key === "Enter")
                ev.currentTarget.parentElement?.querySelector<HTMLButtonElement>(".commands button")?.click();
            }}
          />
          <div className="commands">
            {Object.values(groups)
              .flat()
              .filter(([v]) => v.toLowerCase().includes(query.toLowerCase()))
              .map(entry)}
          </div>
        </Modal>
      )}
    </>
  );
}
export function Toggles({ e }: { e: Editor }) {
  return (
    <div className="row">
      <button title="Command palette · Ctrl K" onClick={() => e.open("Command palette")}>
        <Command />
      </button>
      <button title="Conversation · Ctrl B" onClick={() => e.toggle("chat")}>
        <PanelLeft />
      </button>
      <button title="Properties · Ctrl Shift P" onClick={() => e.toggle("properties")}>
        <PanelRight />
      </button>
      <button title="Focus mode · Shift F" onClick={() => e.maximize(!e.focus)}>
        <Maximize2 />
      </button>
    </div>
  );
}
