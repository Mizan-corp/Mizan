/**
 * Typed API client.
 *
 * Cross-origin deployments (e.g. GitHub Pages) use Bearer auth — exempt from
 * CSRF. Same-origin deployments use the cookie session and echo the readable
 * csrf_token cookie in the X-CSRF-Token header on mutating requests.
 * The admin and owner panels (COOKIE_SESSION) have no token: their session is an
 * httpOnly cookie on their API, and writes carry its CSRF token from memory.
 */
import { english } from "@/lib/format";
import { COOKIE_SESSION, useAuth } from "@/stores/auth";

// Each app points at its own backend (system / website / admin) via VITE_API_URL,
// set in that app's .env.development / .env.production.
const RAW_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";

export class ApiError extends Error {
  status: number;
  /** The server's whole answer, when it said more than a message (which field is wrong, and why). */
  body?: unknown;
  constructor(status: number, message: string, body?: unknown) {
    super(message);
    this.status = status;
    this.body = body;
  }
}

/** What to say when the server refused a value: its own sentence when it wrote one (a check, or a number it can't
 * read), never the validator's English or a field's code name. The whole answer stays in ApiError.body. */
function refusedValue(detail: { type?: string; msg?: string; msg_en?: string }[]): string {
  const said = detail.find((d) => /[\u0600-\u06FF]/.test(d?.msg ?? ""));
  if (said) return (english() && said.msg_en) || said.msg!.replace(/^Value error, /, "");
  return english() ? "One of the values isn't right. Check what you typed and try again." : "فيه خانة مكتوبة غلط. راجع اللي كتبته وجرّب تاني.";
}

/** No usable answer came: no connection, a timeout, or a server that is down (a gateway's 502-504,
 * Cloudflare's 52x). The request may still have been done. Anything else is the server's answer. */
export function isUnreachable(err: unknown): boolean {
  if (!(err instanceof ApiError)) return err instanceof TypeError || err instanceof DOMException;
  return err.status === 0 || err.status === 408 || (err.status >= 502 && err.status <= 504) || (err.status >= 520 && err.status <= 527);
}

/** An error opening or downloading a document (openPrintDoc, downloadExport): an ApiError the
 * app can tell apart, to show it even when the caller didn't catch it. */
export class DocumentError extends ApiError {}

function asDocumentError(err: unknown): DocumentError {
  if (err instanceof DocumentError) return err;
  if (err instanceof ApiError) return new DocumentError(err.status, err.message);
  return new DocumentError(0, "تعذر فتح المستند. حاول مرة أخرى.");
}

function isSameOrigin(): boolean {
  return RAW_BASE.startsWith("/") && !RAW_BASE.includes("//");
}

async function request<T>(
  method: string,
  path: string,
  opts: { json?: unknown; form?: FormData; query?: Record<string, string | number | undefined>; raw?: boolean; timeoutMs?: number } = {},
): Promise<T> {
  const token = useAuth.getState().token;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  // A panel's cookie session: its writes carry the session's own CSRF token (E1-12).
  const csrf = useAuth.getState().csrf;
  if (COOKIE_SESSION && csrf && method !== "GET") headers["X-CSRF-Token"] = csrf;

  let body: string | FormData | undefined;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  } else if (opts.form) {
    body = opts.form;
  }

  if (isSameOrigin() && method !== "GET" && !COOKIE_SESSION) {
    const csrf = document.cookie
      .split("; ")
      .find((c) => c.startsWith("csrf_token="))
      ?.split("=")[1];
    if (csrf) headers["X-CSRF-Token"] = decodeURIComponent(csrf);
  }

  const base = RAW_BASE.replace(/\/+$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(base + cleanPath, window.location.origin);
  for (const [k, v] of Object.entries(opts.query ?? {})) {
    if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  }

  // Covers the answer's body too: a connection can drop after the headers.
  const signal = opts.timeoutMs && "timeout" in AbortSignal ? AbortSignal.timeout(opts.timeoutMs) : undefined;
  let res: Response;
  try {
    res = await fetch(url.toString(), {
      method,
      headers,
      body,
      credentials: isSameOrigin() ? "same-origin" : "include",
      signal,
    });
  } catch {
    // network-level failure (offline / CORS / DNS) — fetch throws TypeError with an English message
    throw new ApiError(0, "تعذر الاتصال بالخادم — تحقق من اتصال الإنترنت");
  }

  if (res.status === 401 && (useAuth.getState().token || (COOKIE_SESSION && useAuth.getState().csrf))) {
    useAuth.getState().logout();
  }

  if (!res.ok) {
    let msg = `فشل الطلب (${res.status})`;
    let body: unknown;
    try {
      const ct = res.headers.get("content-type") ?? "";
      if (ct.includes("application/json")) {
        const d = await res.json();
        body = d;
        if (typeof d?.detail === "string" && d.detail.trim()) msg = (english() && d.detail_en) || d.detail;
        else if (Array.isArray(d?.detail)) {
          msg = refusedValue(d.detail);
        }
      }
    } catch {
      /* keep default message */
    }
    throw new ApiError(res.status, msg, body);
  }

  if (opts.raw) return res as unknown as T;
  // No content (204): the server may still label it JSON, and parsing the empty body would throw.
  if (res.status === 204 || res.headers.get("content-length") === "0") return undefined as T;
  const ct = res.headers.get("content-type") ?? "";
  try {
    if (ct.includes("application/json")) return (await res.json()) as T;
    return (await res.text()) as unknown as T;
  } catch {
    throw new ApiError(0, "انقطع الاتصال قبل اكتمال الرد");
  }
}

export interface RequestOptions {
  /** Give up after this long, as if there were no connection (ApiError status 0). */
  timeoutMs?: number;
}

export const api = {
  get: <T>(path: string, query?: Record<string, string | number | undefined>, options?: RequestOptions) =>
    request<T>("GET", path, { query, ...options }),
  post: <T>(path: string, json?: unknown, options?: RequestOptions) => request<T>("POST", path, { json, ...options }),
  put: <T>(path: string, json?: unknown) => request<T>("PUT", path, { json }),
  patch: <T>(path: string, json?: unknown) => request<T>("PATCH", path, { json }),
  del: <T>(path: string) => request<T>("DELETE", path),
  postForm: <T>(path: string, form: FormData) => request<T>("POST", path, { form }),
};

/** Fetch a session-protected image and hand back an object URL (the caller revokes it).
 *  <img src> cannot send the Bearer header on cross-origin builds, so store/listing media
 *  load through here. Errors surface as a thrown ApiError like any other request. */
export async function fetchMediaUrl(path: string): Promise<string> {
  const url = new URL(
    RAW_BASE.replace(/\/+$/, "") + (path.startsWith("/") ? path : `/${path}`),
    window.location.origin,
  );
  let res: Response;
  try {
    res = await fetch(url.toString(), {
      headers: authHeaders(),
      credentials: isSameOrigin() ? "same-origin" : "include",
    });
  } catch {
    throw new ApiError(0, "تعذر الاتصال بالخادم — تحقق من اتصال الإنترنت");
  }
  if (!res.ok) throw new ApiError(res.status, `فشل الطلب (${res.status})`);
  return URL.createObjectURL(await res.blob());
}

/** The absolute URL of an API path, for links the browser loads itself (an <img src> to a
 *  short-lived signed link). Never put the session token in such a URL. */
export function apiUrl(path: string): string {
  return new URL(RAW_BASE.replace(/\/+$/, "") + (path.startsWith("/") ? path : `/${path}`), window.location.origin).toString();
}

/** Open a server-rendered document (print/PDF) in a new tab.
 *
 * Print endpoints require a short-lived scope=print token (POST /auth/print-token,
 * 60s TTL) — the session token is rejected by design. If the token can't be had the tab
 * closes and the ApiError (Arabic) is thrown for the caller to show; an error of the
 * document itself (no permission, not found) is shown by the server in the tab. */
export async function openPrintDoc(path: string, params?: Record<string, string | number | undefined>): Promise<void> {
  // open the tab synchronously (inside the user gesture) so popup blockers
  // allow it, then navigate it once the short-lived print token arrives
  const win = window.open("about:blank", "_blank");
  try {
    const { token } = await request<{ token: string }>("POST", "/auth/print-token", { json: {} });
    const url = new URL(RAW_BASE + path, window.location.origin);
    for (const [k, v] of Object.entries(params ?? {})) {
      if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
    }
    url.searchParams.set("token", token);
    if (win) win.location.href = url.toString();
    else window.location.href = url.toString();
  } catch (err) {
    win?.close();
    throw asDocumentError(err);
  }
}

/**
 * Sign the current session out on the server too (#77), then clear it here. The request is
 * sent with keepalive, so navigating away right after doesn't cancel it; failures are ignored
 * (the token still expires on its own).
 */
export function signOutSession(path = "/auth/logout"): void {
  const token = useAuth.getState().token;
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  const session = useAuth.getState().csrf;
  if (COOKIE_SESSION && session) headers["X-CSRF-Token"] = session;
  else if (isSameOrigin()) {
    const csrf = document.cookie.split("; ").find((c) => c.startsWith("csrf_token="))?.split("=")[1];
    if (csrf) headers["X-CSRF-Token"] = decodeURIComponent(csrf);
  }
  const url = new URL(RAW_BASE.replace(/\/+$/, "") + path, window.location.origin);
  fetch(url.toString(), { method: "POST", headers, credentials: "include", keepalive: true }).catch(() => undefined);
  useAuth.getState().logout();
}

/** Download an Excel export with proper auth (links can't send Bearer headers). */
export async function downloadExport(path: string, params?: Record<string, string | number | string[] | undefined>, filename = "export.xlsx"): Promise<void> {
  const url = new URL(RAW_BASE + path, window.location.origin);
  for (const [k, v] of Object.entries(params ?? {})) {
    if (Array.isArray(v)) v.forEach((one) => url.searchParams.append(k, one));
    else if (v !== undefined && v !== "") url.searchParams.set(k, String(v));
  }
  let res: Response;
  try {
    // "same-origin" is fetch's default; a panel's session is a cookie on its API's host.
    res = await fetch(url.toString(), { headers: authHeaders(), credentials: COOKIE_SESSION ? "include" : "same-origin" });
  } catch {
    throw new DocumentError(0, "تعذر الاتصال بالخادم — تحقق من اتصال الإنترنت");
  }
  if (!res.ok) {
    // The server's own message (Arabic) when it sent one: "no permission", "branch not found"…
    let msg = `فشل تنزيل الملف (${res.status})`;
    try {
      if ((res.headers.get("content-type") ?? "").includes("application/json")) {
        const d = await res.json();
        if (typeof d?.detail === "string" && d.detail.trim()) msg = d.detail;
      }
    } catch {
      /* keep the default message */
    }
    throw new DocumentError(res.status, msg);
  }
  const blob = await res.blob();
  // A printable page instead of the PDF (e.g. receipts where the server can't render PDFs):
  // keep the name, fix the extension so it opens in the browser.
  if ((res.headers.get("content-type") ?? "").startsWith("text/html")) filename = filename.replace(/\.[a-z0-9]+$/i, "") + ".html";
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** The session's token on every request, as request() sends it: a session handed over from the
 * owner panel lives only in the app, with no cookie, so a same-origin download without it was
 * refused (401, #118). */
function authHeaders(): Record<string, string> {
  const token = useAuth.getState().token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}
