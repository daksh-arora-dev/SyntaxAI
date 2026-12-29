"use client";

import { useState, type FormEvent } from "react";
import { ArrowRight, Eye, EyeOff, MailCheck, Sparkles } from "lucide-react";
import { browserClient } from "@/lib/supabase";

export function AccessPanel({ children }: { children: React.ReactNode }) {
  return (
    <main className="access-page">
      <div className="access-panel">
        <div className="brand-panel">
          <div className="flex items-center gap-2 font-semibold">
            <Sparkles size={20} aria-hidden /> AI Marketing Manager
          </div>
          <div className="bloom" aria-hidden>
            {Array.from({ length: 16 }, (_, i) => (
              <i key={i} style={{ transform: `rotate(${i * 22.5}deg)` }} />
            ))}
          </div>
          <span className="hidden text-sm text-white/80 md:block">Applied AI Club</span>
        </div>
        <div className="access-content">{children}</div>
      </div>
    </main>
  );
}

export function AuthForm({ notice = "", disabled = false }: { notice?: string; disabled?: boolean }) {
  const [signup, setSignup] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [pending, setPending] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState(notice);

  function changeMode(create: boolean) {
    setSignup(create);
    setPassword("");
    setVisible(false);
    setConfirm(false);
    setError(disabled ? notice : "");
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending || disabled) return;
    setPending(true);
    setError("");
    try {
      const auth = browserClient().auth;
      const credentials = { email: email.trim(), password };
      const result = signup
        ? await auth.signUp({
            ...credentials,
            options: { emailRedirectTo: window.location.origin + "/" },
          })
        : await auth.signInWithPassword(credentials);

      if (result.error) {
        setError(result.error.message);
      } else if (signup && !result.data.session) {
        setPassword("");
        setConfirm(true);
      }
      // The session listener opens the workspace on successful authentication.
    } catch {
      setError("Couldn’t reach the sign-in service. Please try again.");
    } finally {
      setPending(false);
    }
  }

  if (confirm) {
    return (
      <AccessPanel>
        <div role="status">
          <MailCheck className="mb-5 text-primary" size={36} />
          <h1>Check your email</h1>
          <p className="mt-3 break-words text-slate-600">
            Follow the confirmation link sent to <strong>{email.trim()}</strong> to finish signing up.
            Open it in this browser, or sign in here after confirming.
          </p>
        </div>
        <button className="primary-action mt-8" onClick={() => changeMode(false)}>Back to sign in</button>
      </AccessPanel>
    );
  }

  return (
    <AccessPanel>
      <h1>{signup ? "Create your account" : "Welcome back"}</h1>
      <p className="mt-2 text-sm text-slate-600">
        {signup ? "Use your email to get started." : "Sign in to your marketing workspace."}
      </p>
      <form onSubmit={submit} className="mt-8 space-y-5">
        <label className="field">
          Email address
          <input type="email" autoComplete="email" placeholder="you@company.com" required
            value={email} onChange={(event) => setEmail(event.target.value)} />
        </label>
        <div>
          <label className="field" htmlFor="password">Password</label>
          <div className="relative">
            <input id="password" required type={visible ? "text" : "password"}
              autoComplete={signup ? "new-password" : "current-password"}
              className="w-full pr-12!" placeholder={signup ? "Choose a password" : "Enter your password"}
              value={password} onChange={(event) => setPassword(event.target.value)} />
            <button type="button" aria-label={visible ? "Hide password" : "Show password"}
              onClick={() => setVisible(!visible)}
              className="absolute inset-y-0 right-0 grid w-12 place-items-center text-slate-500">
              {visible ? <EyeOff size={18} /> : <Eye size={18} />}
            </button>
          </div>
        </div>
        {error && <p className="text-sm text-red-800" role="alert">{error}</p>}
        <button className="primary-action" disabled={pending || disabled}>
          {pending ? "Please wait…" : signup ? "Create account" : "Sign in"}
          <ArrowRight size={18} />
        </button>
      </form>
      <p className="mt-7 text-center text-sm text-slate-600">
        {signup ? "Already have an account? " : "New here? "}
        <button className="font-semibold text-primary hover:underline"
          disabled={pending} onClick={() => changeMode(!signup)}>
          {signup ? "Sign in" : "Create an account"}
        </button>
      </p>
    </AccessPanel>
  );
}
