"use client";

import { LogIn } from "lucide-react";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import { passwordLogin, signIn, type AuthState } from "@/lib/platformAuth";
import { Button, Field, inputCls, Spinner } from "./ui";

const AuthContext = createContext<AuthState>({ mode: "open" });
export const useAuth = () => useContext(AuthContext);

/**
 * Renders the app only once sign-in is settled. Locally (sso disabled) that is immediate.
 * On WorkflowHub the platform token is exchanged for a session first; if that is not possible
 * (opened outside the gate, or signed out) the fallback form asks for the PLATFORM email + password.
 */
export default function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState | null>(null);

  useEffect(() => {
    signIn().then(setState, () => setState({ mode: "signed-out" }));
    const onSignedOut = () => setState({ mode: "signed-out" });
    window.addEventListener("asi:signed-out", onSignedOut);
    return () => window.removeEventListener("asi:signed-out", onSignedOut);
  }, []);

  if (state === null) {
    return <div className="flex min-h-screen items-center justify-center"><Spinner label="Signing in…" /></div>;
  }
  if (state.mode === "signed-out") return <SignInForm error={state.error} onDone={setState} />;
  return <AuthContext.Provider value={state}>{children}</AuthContext.Provider>;
}

function SignInForm({ error, onDone }: { error?: string; onDone: (s: AuthState) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | undefined>(error);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setMsg(undefined);
    try {
      const user = await passwordLogin(email.trim(), password);
      onDone({ mode: "signed-in", user });
    } catch (err) {
      setMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-page px-4">
      <form onSubmit={submit} className="w-full max-w-sm rounded-lg border border-line bg-surface p-6 shadow-sm">
        <div className="text-lg font-semibold tracking-tight">AI Stock Intelligence</div>
        <p className="mt-1 text-sm text-ink-2">Sign in with your WorkflowHub platform account.</p>
        <div className="mt-5 space-y-3">
          <Field label="Email"><input className={inputCls} type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></Field>
          <Field label="Password"><input className={inputCls} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></Field>
        </div>
        {msg && <div className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-neg">{msg}</div>}
        <Button type="submit" variant="primary" className="mt-4 w-full justify-center" loading={busy}><LogIn className="h-4 w-4" />Sign in</Button>
      </form>
    </div>
  );
}
