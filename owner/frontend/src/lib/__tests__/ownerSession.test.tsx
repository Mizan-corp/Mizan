// @vitest-environment jsdom
/**
 * The owner panel keeps no token (E1-12): the session is an httpOnly cookie on the owner API. These
 * run the real store, API client and pages against a fake server.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Call = { url: string; method: string; headers: Record<string, string>; body?: unknown; credentials?: string };
const OWNER = { id: "o1", login: "salma", full_name: "سلمى", email: null, tour_done: true };
let calls: Call[];
let signedIn: boolean;
let root: Root | null = null;
const replace = vi.fn();

function answer(status: number, body: unknown) {
  return new Response(status === 204 ? null : JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** The two APIs, as the panel sees them. The cookie itself never shows up in a page's fetch. */
function server(url: string, init: RequestInit = {}): Response {
  const { pathname } = new URL(url, "http://localhost");
  const method = init.method ?? "GET";
  const headers = (init.headers ?? {}) as Record<string, string>;
  const body = init.body ? JSON.parse(String(init.body)) : undefined;
  calls.push({ url: pathname, method, headers, body, credentials: init.credentials });
  if (pathname === "/system-api/account/login") return answer(200, { exchange: "one-time-code-123" });
  if (pathname === "/api/account/session") {
    signedIn = body.code === "one-time-code-123";
    return signedIn ? answer(200, { csrf_token: "csrf-1", expires_in: 28800 }) : answer(401, { detail: "no" });
  }
  if (!signedIn) return answer(401, { detail: "Not authenticated" });
  if (pathname === "/api/account/me" && method === "GET") return answer(200, { ...OWNER, csrf_token: "csrf-1" });
  if (method !== "GET" && headers["X-CSRF-Token"] !== "csrf-1") return answer(403, { detail: "CSRF token missing or invalid" });
  if (pathname === "/api/account/logout") {
    signedIn = false;
    return answer(204, null);
  }
  if (pathname === "/api/account/password") return answer(200, { ok: true, workspace_logins_updated: 1, csrf_token: "csrf-2" });
  if (pathname === "/api/account/workspaces") return answer(200, { items: [], offered: [] });
  return answer(200, {});
}

const settle = (ms = 0) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
async function until(what: () => boolean, label: string) {
  for (let i = 0; i < 100; i++) {
    if (what()) return;
    await settle(20);
  }
  throw new Error(`never happened: ${label}; page: ${document.body.textContent?.slice(0, 200)}`);
}

async function open(path: string) {
  const { default: App } = await import("@app/App");
  const box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  await act(async () => {
    root!.render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><App /></MemoryRouter></QueryClientProvider>);
  });
  return client;
}

function type(label: string, value: string) {
  const field = [...document.querySelectorAll("label")].find((l) => l.textContent?.includes(label));
  const input = (field?.querySelector("input") ?? document.getElementById(field?.getAttribute("for") ?? "")) as HTMLInputElement;
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
}

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.resetModules();
  vi.stubEnv("VITE_APP_KIND", "owner");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => server(String(url), init)));
  vi.stubGlobal("matchMedia", () => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
  calls = [];
  signedIn = false;
  replace.mockReset();
  localStorage.clear();
  document.cookie = "mizan_owner_here=; Max-Age=0; Path=/";
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { ...new URL("http://localhost/"), href: "http://localhost/", origin: "http://localhost", protocol: "http:",
             pathname: "/", search: "", hash: "", replace, assign: vi.fn() },
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  document.body.innerHTML = "";
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the owner's session", () => {
  it("signs in with a one-time code and keeps no token anywhere in the page", async () => {
    await open("/login");
    await until(() => !!document.querySelector("form"), "the sign-in form");
    await act(async () => { type("اسم المستخدم", "salma"); type("كلمة المرور", "secret123"); });
    await act(async () => { document.querySelector("form")!.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })); });
    await until(() => calls.some((c) => c.url === "/api/account/workspaces"), "the panel's home");

    const exchange = calls.find((c) => c.url === "/api/account/session")!;
    expect(exchange.body).toEqual({ code: "one-time-code-123" });
    const { useAuth } = await import("@/stores/auth");
    expect(useAuth.getState().token).toBeNull();
    expect(useAuth.getState().csrf).toBe("csrf-1");
    expect(JSON.stringify({ ...localStorage })).not.toMatch(/token|csrf|one-time-code/);
    expect(document.cookie).toContain("mizan_owner_here=1");
    expect(document.cookie).not.toMatch(/csrf-1|one-time/);
    expect(calls.every((c) => !("Authorization" in c.headers))).toBe(true);
  });

  it("a reloaded page is still signed in, and its writes carry the CSRF token again", async () => {
    signedIn = true;
    await open("/");
    await until(() => calls.some((c) => c.url === "/api/account/workspaces"), "the panel's home");
    expect(replace).not.toHaveBeenCalled();
    const { actions } = await import("@app/lib/data");
    await actions.tourDone();
    expect(calls.at(-1)).toMatchObject({ url: "/api/account/tour-done", method: "POST", headers: { "X-CSRF-Token": "csrf-1" } });
  });

  it("without a session it goes to the sign-in page, and comes back to the page asked for", async () => {
    Object.assign(window.location, { pathname: "/invoices" });
    await open("/invoices");
    await until(() => replace.mock.calls.length > 0, "the sign-in page");
    expect(String(replace.mock.calls[0][0])).toContain("/login?next=%2Finvoices");
  });

  it("a session that ends while the panel is open goes to the sign-in page", async () => {
    signedIn = true;
    await open("/");
    await until(() => calls.some((c) => c.url === "/api/account/workspaces"), "the panel's home");
    signedIn = false;
    const { actions } = await import("@app/lib/data");
    await act(async () => { await actions.tourDone().catch(() => undefined); });
    await until(() => replace.mock.calls.length > 0, "the sign-in page");
    expect(document.cookie).not.toContain("mizan_owner_here=1");
  });

  it("a password change carries on with the new session's CSRF token", async () => {
    signedIn = true;
    const { useAuth } = await import("@/stores/auth");
    useAuth.getState().setCsrf("csrf-1");
    const { actions } = await import("@app/lib/data");
    await actions.changePassword({ current_password: "a", new_password: "b" });
    expect(useAuth.getState().csrf).toBe("csrf-2");
  });

  it("drops the token an earlier version kept in this browser", async () => {
    localStorage.setItem("mizan.session.owner", JSON.stringify({ token: "old-bearer", user: null }));
    const { useAuth } = await import("@/stores/auth");
    expect(useAuth.getState().token).toBeNull();
    expect(localStorage.getItem("mizan.session.owner")).toBeNull();
  });

  it("the website's sign-out ends the session on the server, then goes back to the website", async () => {
    signedIn = true;
    document.cookie = "mizan_owner_here=1; Path=/";
    Object.assign(window.location, { pathname: "/signout" });
    const { handleSignOutRoute } = await import("@app/lib/session");
    expect(handleSignOutRoute()).toBe(true);
    await until(() => replace.mock.calls.length > 0, "the website");
    expect(calls.at(-1)).toMatchObject({ url: "/api/account/logout", method: "POST", headers: { "X-CSRF-Token": "csrf-1" } });
    expect(signedIn).toBe(false);
    expect(document.cookie).not.toContain("mizan_owner_here=1");
  });
});
