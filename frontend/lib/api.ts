import { signIn } from "./platformAuth";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T = any>(path: string, init?: RequestInit): Promise<T> {
  const isForm = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const send = () =>
    fetch(`/api${path}`, {
      ...init,
      headers: isForm ? init?.headers : { "Content-Type": "application/json", ...(init?.headers || {}) },
    });
  let r = await send();
  // On WorkflowHub the session cookie can expire; sign in again with the current platform login once.
  if (r.status === 401 && !path.startsWith("/auth/")) {
    const state = await signIn({ force: true });
    if (state.mode === "signed-in") r = await send();
    else if (state.mode === "signed-out") window.dispatchEvent(new Event("asi:signed-out"));
  }
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const j = await r.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {}
    throw new ApiError(msg || `Request failed (${r.status})`, r.status);
  }
  const text = await r.text();
  return (text ? JSON.parse(text) : null) as T;
}

export const post = <T = any>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
export const put = <T = any>(path: string, body?: unknown) => api<T>(path, { method: "PUT", body: JSON.stringify(body) });
export const del = <T = any>(path: string) => api<T>(path, { method: "DELETE" });
export const fileUrl = (rel: string) => `/api/files/${rel}`;
