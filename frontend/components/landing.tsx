"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, ArrowUpRight, Menu, Pause, Play, X } from "lucide-react";
import { Agents } from "./agents";
import { AuthForm } from "./auth-form";
import { Brand, Credit } from "./brand";

const agents = [
  {
    role: "Planner",
    summary: "Turn one brief into a week of Instagram posts.",
    task: "Maps out posts and picks times from your calendar.",
    detail: "Choose a goal, a post count and the times you can publish. The planner proposes a sequence of captions and visual briefs, with one slot per day.",
  },
  {
    role: "Designer",
    summary: "Create graphics and narrated reels from your brand assets.",
    task: "Composes posters and renders short, narrated reels.",
    detail: "Start with a headline and a reference image. The designer lays out a square poster or builds a vertical reel with an optional voiceover.",
  },
  {
    role: "Writer",
    summary: "Draft replies to comments and DMs in your brand’s voice.",
    task: "Drafts replies and flags conversations that need you.",
    detail: "The writer uses your product facts and recent messages to draft a reply in the customer’s language. Complaints and sensitive questions go to you.",
  },
  {
    role: "Reviewer",
    summary: "Check every caption and reply before it goes live.",
    task: "Checks facts, private details and phrases you’ve ruled out.",
    detail: "The reviewer checks each draft against your brand rules. If details change, the draft needs another review. You decide what gets published.",
  },
];

type Panel = "signin" | "signup" | "about" | number;

function Dialog({ children, close, label }: {
  children: React.ReactNode;
  close: () => void;
  label: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className="overlay" aria-label={label} onCancel={close}
      onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
      <div className="dialog-body">
        <button className="round close" aria-label="Close" onClick={close}><X size={20} /></button>
        <Brand />
        {children}
      </div>
    </dialog>
  );
}

export function Landing({ notice, available, loading }: {
  notice: string;
  available: boolean;
  loading: boolean;
}) {
  const [panel, setPanel] = useState<Panel | null>(null);
  const [showRoles, setShowRoles] = useState(false);
  const [menu, setMenu] = useState(false);
  const [focus, setFocus] = useState<number | null>(null);
  const [paused, setPaused] = useState<boolean | null>(null);
  const stage = useRef<HTMLElement>(null);

  useEffect(() => {
    if (notice) setPanel("signin");
  }, [notice]);

  useEffect(() => {
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => setPaused(motion.matches);
    sync();
    motion.addEventListener("change", sync);
    return () => motion.removeEventListener("change", sync);
  }, []);

  function open(next: Panel | null) {
    setMenu(false);
    setFocus(null);
    setPanel(next);
  }

  function view(roles: boolean) {
    setShowRoles(roles);
    open(null);
  }

  const stopped = paused !== false || panel !== null;
  return (
    <div className="landing" data-paused={stopped} onKeyDown={event => {
      if (event.key === "Escape") setMenu(false);
    }}>
      <header className="site-header">
        <button onClick={() => view(false)} aria-label="SyntaxAI home"><Brand /></button>
        <nav id="navigation" className="site-nav" data-open={menu} aria-label="Main">
          <button aria-pressed={!showRoles} onClick={() => view(false)}>Home</button>
          <button aria-pressed={showRoles} onClick={() => view(true)}>Agents</button>
          <button onClick={() => open("about")}>About</button>
        </nav>
        <div className="account">
          <button className="pill light" onClick={() => open("signin")}>Sign in</button>
          <button className="pill blue" onClick={() => open("signup")}>Sign up</button>
          <button aria-label={menu ? "Close navigation" : "Open navigation"} className="mobile-menu"
            aria-expanded={menu} aria-controls="navigation" onClick={() => setMenu(!menu)}>
            {menu ? <X /> : <Menu />}
          </button>
        </div>
      </header>

      <main className="stage" ref={stage} onClick={() => setMenu(false)}>
        <h1 key={String(showRoles)} aria-live="polite">
          {showRoles ? <>Meet<br />the<br />agents</> : <>Why<br />Choose<br />SyntaxAI?</>}
        </h1>
        <Agents paused={stopped} focus={focus} stage={stage} />
        {agents.map(({ role, summary, task }, i) => (
          <button className="feature" key={role} onClick={() => open(i)}
            onPointerEnter={() => setFocus(i)} onPointerLeave={() => setFocus(null)}
            onFocus={() => setFocus(i)} onBlur={() => setFocus(null)}
            aria-haspopup="dialog">
            <span className="number">0{i + 1}</span>
            <ArrowUpRight className="expand" size={20} aria-hidden />
            <span className="copy" key={String(showRoles)}>
              {showRoles ? <><strong>{role}</strong>{task}</> : summary}
            </span>
          </button>
        ))}
      </main>

      <footer className="site-footer">
        <Credit />
        <Link href="/studio" className="studio-link">Open creative studio <ArrowUpRight size={16}/></Link>
        <button className="round motion" aria-label={paused ? "Play animation" : "Pause animation"}
          onClick={() => setPaused(!paused)}>
          {paused ? <Play size={14} fill="currentColor" /> : <Pause size={14} fill="currentColor" />}
        </button>
      </footer>

      {panel !== null && (
        <Dialog close={() => open(null)} label={typeof panel === "number" ? agents[panel].role :
          panel === "about" ? "About SyntaxAI" : "Account access"}>
          {panel === "signin" || panel === "signup" ? (
            <AuthForm initialSignup={panel === "signup"} notice={notice} available={available && !loading} />
          ) : panel === "about" ? (
            <div className="detail">
              <h2>About SyntaxAI</h2>
              <p>SyntaxAI brings campaign planning, post design and customer replies into one Instagram workspace. Your brand rules guide the drafts. You give the final approval.</p>
              <Credit />
              <button className="primary-action" onClick={() => view(true)}>Meet the agents <ArrowRight size={18} /></button>
            </div>
          ) : (
            <div className="detail">
              <div key={panel} aria-live="polite">
                <span className="number">0{panel + 1}</span>
                <h2>{agents[panel].role}</h2>
                <p>{agents[panel].detail}</p>
              </div>
              <div className="flex gap-3 items-center">
                <button className="round" aria-label="Previous agent" onClick={() => open((panel + 3) % 4)}><ArrowLeft size={18} /></button>
                <button className="round" aria-label="Next agent" onClick={() => open((panel + 1) % 4)}><ArrowRight size={18} /></button>
                {panel === 1 ?
                  <Link href="/studio" className="pill light ml-auto">Open studio</Link> :
                  <button className="pill light ml-auto" onClick={() => open("signup")}>Sign up</button>}
              </div>
            </div>
          )}
        </Dialog>
      )}
    </div>
  );
}
