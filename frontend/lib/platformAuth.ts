/*
 * WorkflowHub platform sign-in (adapted from the platform's platformAuth.js).
 *
 * The platform's gate adds window.__wfhSso to the page; it hands over the user's platform token
 * (from #sso_token on the first visit, from the gate's cookie afterwards). We send it to our backend,
 * which verifies it with the platform's auth service and sets an HttpOnly session cookie. From then
 * on the browser authenticates every /api call, download and chart image by itself.
 *
 * When the backend reports sso_enabled: false (a local `docker compose up`), nothing here runs.
 */

export type User = { email: string; name: string };
export type AuthState = { mode: "open" } | { mode: "signed-in"; user: User } | { mode: "signed-out"; error?: string };

declare global {
  interface Window {
    __wfhSso?: { token?: () => Promise<string | null> | string | null };
    __wfhSsoToken?: string | null;
  }
}

const SIGNED_OUT = "asi_platform_signed_out"; // tail of the platform login the user signed out of
const LAST = "asi_platform_last"; // tail of the platform login our session cookie was issued for
const mark = (t: string | null) => (t ? t.slice(-24) : null); // never keep a whole token

function ls(key: string, value?: string | null): string | null {
  try {
    if (value === undefined) return localStorage.getItem(key);
    if (value) localStorage.setItem(key, value);
    else localStorage.removeItem(key);
  } catch {}
  return null;
}

/** The token of whoever is signed in to the platform right now, or null. */
async function platformToken(): Promise<string | null> {
  const host = window.__wfhSso;
  if (host && typeof host.token === "function") {
    try {
      const t = await host.token();
      if (t) return t;
    } catch {}
  }
  if (window.__wfhSsoToken) return window.__wfhSsoToken;
  const m = (location.hash || "").match(/[#&]sso_token=([^&]+)/);
  return m ? decodeURIComponent(m[1]) : null;
}

function stripTokenFromUrl() {
  if (!location.hash.includes("sso_token=")) return;
  const cleaned = location.hash.replace(/[#&]sso_token=[^&]*/, "");
  try {
    history.replaceState(null, "", location.pathname + location.search + (cleaned && cleaned !== "#" ? cleaned : ""));
  } catch {}
}

async function json(r: Response) {
  return r.json().catch(() => ({}));
}

let enabledCache: boolean | null = null;

export async function ssoEnabled(): Promise<boolean> {
  // Only a real answer is remembered: right after a start the page can be up a few seconds before the backend.
  for (let i = 0; enabledCache === null && i < 6; i++) {
    if (i) await new Promise((done) => setTimeout(done, 1500));
    try {
      const r = await fetch("/api/auth/platform-config");
      if (r.ok) enabledCache = (await json(r)).sso_enabled === true;
    } catch {}
  }
  return enabledCache ?? false;
}

async function me(): Promise<User | null> {
  const r = await fetch("/api/auth/me");
  return r.ok ? ((await json(r)).user as User) : null;
}

/** Call before the UI renders. `force` after a 401: the session cookie was refused. */
export async function signIn({ force = false } = {}): Promise<AuthState> {
  if (!(await ssoEnabled())) return { mode: "open" };
  const token = await platformToken();
  if (!force) {
    const current = await me();
    // Still signed in, and the platform login has not changed since (or there is none to compare).
    if (current && (!token || mark(token) === ls(LAST) || mark(token) === ls(SIGNED_OUT))) return { mode: "signed-in", user: current };
  }
  if (!token) return { mode: "signed-out" };
  if (!force && mark(token) === ls(SIGNED_OUT)) return { mode: "signed-out" }; // signed out of THIS login
  const r = await fetch("/api/auth/platform-session", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  stripTokenFromUrl();
  const data = await json(r);
  if (!r.ok) {
    console.warn("[auth] platform sign-in refused:", r.status);
    const down = r.status >= 500 ? "The platform's sign-in service can't be reached. Try again in a minute." : undefined;
    return { mode: "signed-out", error: r.status === 403 ? data.detail : down };
  }
  ls(SIGNED_OUT, null);
  ls(LAST, mark(token));
  return { mode: "signed-in", user: data.user };
}

/** Fallback form, when the app is opened outside the platform's gate: PLATFORM email + password. */
export async function passwordLogin(email: string, password: string): Promise<User> {
  const r = await fetch("/api/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await json(r);
  if (!r.ok) throw new Error(data.detail || "Sign-in failed");
  ls(SIGNED_OUT, null);
  return data.user;
}

/** Sign out of this app. The same platform login won't sign in again; a new one will. */
export async function signOut() {
  ls(SIGNED_OUT, mark(await platformToken()) || ls(SIGNED_OUT));
  ls(LAST, null);
  await fetch("/api/auth/logout", { method: "POST" }).catch(() => {});
  location.reload();
}
