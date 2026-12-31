"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { request, type Business } from "./api";

export type BrandProfile = {
  description: string;
  audience: string;
  voice: string;
  goals: string;
  facts: Record<string, string>;
  rules: string[];
  banned_phrases: string[];
  logo_id: string | null;
  valid_until: string | null;
  private_message_days: number | null;
  paused: boolean;
};
export type Profile = { data: BrandProfile; revision: string } | null;
export type Asset = { id: string; label: string; mime: string };
export type Job = {
  id: string;
  kind: "brand" | "post" | "reply" | "campaign" | "insights" | "image" | "video" | "index";
  input: { brief?: string; channel?: string; asset_id?: string; campaign_id?: string };
  result: {
    strategy?: string;
    posts?: { text: string; visual_brief: string }[];
    suggested_times?: string[];
    text?: string;
    visual_brief?: string;
    classification?: { intent: string; sentiment: string };
    summary?: string;
    actions?: string[];
    topics?: string[];
    suggestion?: Pick<BrandProfile, "description" | "audience" | "voice" | "rules">;
    asset_id?: string;
    mime?: string;
  } | null;
  status: string;
  reason?: string;
  version: number;
  account_id?: string;
  approved_by?: string;
  scheduled_at?: string;
  created_at: string;
};
export const BusinessContext = createContext<{business: Business; token: string; userId?: string} | null>(null);

export function useBusiness() {
  const context = useContext(BusinessContext);
  if (!context) throw new Error("Open a business first.");
  const { business, token } = context;
  const api = useCallback(<T,>(path: string, method = "GET", data?: unknown, signal?: AbortSignal, key?: string) => {
    const headers: Record<string, string> = {};
    if (key) headers["Idempotency-Key"] = key;
    const body = data instanceof Blob ? data : JSON.stringify(data);
    return request(token, { method, body, headers, signal }, "/" + business.id + path) as Promise<T>;
  }, [business.id, token]);
  return { business, api, owner: business.role === "owner" };
}

function message(error: unknown) {
  return error instanceof Error ? error.message : "Request failed. Try again.";
}

export function useData<T>(path: string | null, poll = false) {
  const { api } = useBusiness();
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const reload = useCallback(() => setVersion(i => i + 1), []);
  useEffect(() => { setData(undefined); setError(""); }, [path]);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    let timer: number;
    async function load(endpoint: string) {
      try {
        const value = await api<T>(endpoint, "GET", undefined, controller.signal);
        if (controller.signal.aborted) return;
        setData(value);
        setError("");
        if (poll) {
          const active = Array.isArray(value) && value.some(job => ["queued", "running", "sending"].includes(job.status));
          timer = window.setTimeout(() => {
            if (document.hidden) return;
            void load(endpoint);
          }, active ? 4000 : 30000);
        }
      } catch (err) {
        if (!controller.signal.aborted) setError(message(err));
      }
    }
    const resume = () => { if (!document.hidden) reload(); };
    void load(path);
    if (poll) document.addEventListener("visibilitychange", resume);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [api, path, version, poll, reload]);
  return { data, error, reload };
}

export function useAction() {
  const lock = useRef(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  async function run(action: () => Promise<void>, success = "") {
    if (lock.current) return;
    lock.current = true;
    setPending(true);
    setNotice("");
    setError("");
    try {
      await action();
      setNotice(success);
    } catch (err) {
      setError(message(err));
    } finally {
      lock.current = false;
      setPending(false);
    }
  }
  return { pending, error, notice, run };
}

export function localTime(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

export function download(blob: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
