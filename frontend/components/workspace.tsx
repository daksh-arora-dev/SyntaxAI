"use client";

import { usePathname } from "next/navigation";
import { BusinessContext } from "@/lib/marketing";
import Link from "next/link";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import type { Session } from "@supabase/supabase-js";
import { ArrowRight, Building2, LogOut, Plus } from "lucide-react";
import { browserClient } from "@/lib/supabase";
import { BusinessError, createBusiness, getBusinesses, type Business } from "@/lib/api";
import { AccessPanel } from "./auth-form";
import { Brand, Credit } from "./brand";
import { Landing } from "./landing";

function Loading() {
  return <main className="grid min-h-dvh place-items-center" role="status">Opening workspace…</main>;
}

export function Workspace({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [session, setSession] = useState<Session | null>();
  const [unavailable, setUnavailable] = useState(false);
  const [notice, setNotice] = useState("");

  useEffect(() => {
    try {
      const url = new URL(window.location.href);
      const confirming = url.searchParams.has("code") || url.searchParams.has("error") ||
        url.hash.includes("error=");
      const { data } = browserClient().auth.onAuthStateChange((event, next) => {
        // Supabase exchanges the email confirmation code before INITIAL_SESSION.
        if (event === "INITIAL_SESSION" && confirming && !next) {
          setNotice("Sign in if you’ve confirmed your email. Otherwise, check your confirmation link.");
          window.history.replaceState(null, "", url.pathname);
        }
        if (next) setNotice("");
        setSession(next);
      });
      return () => data.subscription.unsubscribe();
    } catch {
      setUnavailable(true);
    }
  }, []);

  if (!session && pathname === "/studio") {
    return <>
      <header className="workspace-nav"><div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-5">
        <Link href="/"><Brand /></Link><Link className="pill light" href="/">Home</Link>
      </div></header>
      <main className="workspace mx-auto max-w-5xl px-6 py-12">{children}<Credit /></main>
    </>;
  }

  if (!session) {
    return <Landing notice={notice} available={!unavailable} loading={!unavailable && session === undefined} />;
  }

  return (
    <BusinessWorkspace key={session.user.id} session={session} onExpired={() => {
      setNotice("Your session expired. Sign in again.");
      setSession(null);
    }}>
      {children}
    </BusinessWorkspace>
  );
}

function BusinessWorkspace({ session, onExpired, children }: {
  session: Session;
  onExpired: () => void;
  children: ReactNode;
}) {
  const [businesses, setBusinesses] = useState<Business[]>();
  const [selected, setSelected] = useState("");
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState(false);
  const [reload, setReload] = useState(0);
  const storageKey = "active-business:" + session.user.id;

  async function signOut(expired = false) {
    try {
      const { error } = await browserClient().auth.signOut({ scope: "local" });
      if (error) throw error;
    } catch {
      setError("Couldn’t sign out. Check your connection and try again.");
    }
    if (expired) onExpired();
  }

  useEffect(() => {
    const controller = new AbortController();
    getBusinesses(session.access_token, controller.signal).then((items) => {
      if (controller.signal.aborted) return;
      setBusinesses(items);
      setLoadError(false);
      const remembered = localStorage.getItem(storageKey);
      setSelected((current) => current || remembered || "");
    }).catch((reason) => {
      if (controller.signal.aborted) return;
      if (reason instanceof BusinessError && reason.status === 401) {
        void signOut(true);
      } else {
        setError(reason instanceof BusinessError ? reason.message : "Couldn’t reach the business API. Check that the server is running and allows this site.");
        setLoadError(true);
      }
    });
    return () => controller.abort();
  }, [session.access_token, storageKey, reload]);

  function selectBusiness(id: string) {
    setSelected(id);
    localStorage.setItem(storageKey, id);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (saving || !name.trim()) return;
    setSaving(true);
    setError("");
    try {
      const result = await createBusiness(session.access_token, name.trim());
      selectBusiness(result.id);
      setName("");
      setAdding(false);
      setBusinesses(undefined);
      setReload((count) => count + 1);
    } catch (reason) {
      if (reason instanceof BusinessError && reason.status === 401) {
        await signOut(true);
      } else {
        // A timeout can occur after the database commits. Recheck before another POST.
        setAdding(false);
        setError("Couldn’t confirm creation. Reload your businesses to check whether it was saved.");
        setLoadError(true);
      }
    } finally {
      setSaving(false);
    }
  }

  const logout = (
    <button type="button" className="logout inline-flex items-center gap-2 text-sm font-medium text-primary"
      disabled={saving} onClick={() => void signOut()}>
      <LogOut size={16} /> Sign out
    </button>
  );

  if (loadError) {
    return (
      <AccessPanel>
        <h1>Check your businesses</h1>
        <p role="alert" className="my-5 text-slate-300">{error || "Check your connection and try again."}</p>
        <button className="primary-action mb-5" onClick={() => {
          setError("");
          setLoadError(false);
          setBusinesses(undefined);
          setReload((count) => count + 1);
        }}>Reload businesses</button>
        {logout}
      </AccessPanel>
    );
  }

  if (!businesses) return <Loading />;
  const active = businesses.find((item) => item.id === selected) ?? businesses[0];

  if (adding || !active) {
    return (
      <AccessPanel>
        <h1>{active ? "Add a business" : "Create your business"}</h1>
        <p className="mt-2 break-words text-sm text-slate-300">
          You’ll be the owner with <strong>{session.user.email}</strong>.
        </p>
        <form onSubmit={submit} className="my-7 space-y-5">
          <label className="field">
            Business name
            <input required autoComplete="organization" placeholder="Your business name"
              value={name} onChange={(event) => setName(event.target.value)} />
          </label>
          {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
          <button disabled={!name.trim() || saving} className="primary-action">
            {saving ? "Creating…" : "Create business"} <ArrowRight size={18} />
          </button>
        </form>
        <div className="flex justify-between">
          {active && <button disabled={saving} className="text-sm" onClick={() => {
            setAdding(false);
            setName("");
            setError("");
          }}>Cancel</button>}
          {logout}
        </div>
      </AccessPanel>
    );
  }

  return (
    <>
      <header className="workspace-nav">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-6 py-5">
          <Link href="/"><Brand /></Link>
          <div className="flex min-w-0 flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-sm">
              <Building2 size={16} />
              <select aria-label="Active business" className="max-w-44 truncate font-semibold"
                value={active.id} onChange={(event) => selectBusiness(event.target.value)}>
                {businesses.map((item) => (
                  <option key={item.id} value={item.id}>{item.name} · {item.role}</option>
                ))}
              </select>
            </label>
            <button className="flex items-center gap-1 text-sm" onClick={() => setAdding(true)}>
              <Plus size={15} /> Add business
            </button>
            {logout}
          </div>
        </div>
      </header>
      <main key={active.id} className="workspace mx-auto max-w-5xl px-6 py-12">
        {error && <p role="alert" className="mb-4 text-rose-300">{error}</p>}
        <BusinessContext.Provider value={{ business: active, token: session.access_token }}>
          {children}
        </BusinessContext.Provider>
        <Credit />
      </main>
    </>
  );
}
