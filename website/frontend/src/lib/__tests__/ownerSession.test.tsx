// @vitest-environment jsdom
/**
 * The website and the owner's session (E1-12): it is an httpOnly cookie on the owner API, so the
 * website holds no token, and it asks the API only in a browser where an owner signed in.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const MARK = "mizan_owner_here=1";
const assign = vi.fn();
const replace = vi.fn();
let calls: { url: string; init: RequestInit }[];
let signedIn: boolean;
let root: Root | null = null;

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

function ownerApi(url: string, init: RequestInit = {}): Response {
  calls.push({ url, init });
  const { pathname } = new URL(url);
  if (pathname.endsWith("/account/session")) {
    signedIn = JSON.parse(String(init.body)).code === "one-time-code";
    return signedIn ? json(200, { csrf_token: "csrf-1", expires_in: 28800 }) : json(401, { detail: "no" });
  }
  return signedIn ? json(200, { full_name: "سلمى", csrf_token: "csrf-1" }) : json(401, { detail: "Not authenticated" });
}

async function show() {
  const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query"); // after resetModules
  const { useOwner } = await import("@app/lib/ownerSession");
  const Who = () => <p>{useOwner()?.fullName ?? "visitor"}</p>;
  const box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  const page = (
    <QueryClientProvider client={new QueryClient()}>
      <Who />
    </QueryClientProvider>
  );
  await act(async () => { root!.render(page); });
  return { text: () => box.textContent, page };
}

const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 30)); });

beforeEach(() => {
  (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
  vi.resetModules();
  vi.stubEnv("VITE_OWNER_API_URL", "http://owner-api.test/api");
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => ownerApi(String(url), init)));
  calls = [];
  signedIn = false;
  assign.mockReset();
  replace.mockReset();
  localStorage.clear();
  document.cookie = "mizan_owner_here=; Max-Age=0; Path=/";
  Object.defineProperty(window, "location", {
    configurable: true,
    value: { origin: "http://localhost", protocol: "http:", pathname: "/", search: "", hash: "", assign, replace },
  });
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  document.body.innerHTML = "";
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("the website and the owner's session", () => {
  it("a visitor's page never calls the owner API", async () => {
    const { text } = await show();
    await settle();
    expect(text()).toBe("visitor");
    expect(calls).toEqual([]);
    expect(document.cookie).toBe("");
  });

  it("the pre-rendered page is a visitor's, and asks nothing", async () => {
    document.cookie = `${MARK}; Path=/`;
    const { page } = await show();
    calls = [];
    expect(renderToString(page)).toBe("<p>visitor</p>");
    expect(calls).toEqual([]);
  });

  it("after a sign-in it asks with the cookie, never with a token", async () => {
    signedIn = true;
    document.cookie = `${MARK}; Path=/`;
    const { text } = await show();
    await settle();
    expect(text()).toBe("سلمى");
    expect(calls).toHaveLength(1);
    expect(calls[0].url).toBe("http://owner-api.test/api/account/me");
    expect(calls[0].init).toEqual({ credentials: "include" });
  });

  it("an expired session is a visitor again, and is asked about once", async () => {
    document.cookie = `${MARK}; Path=/`;
    const { text } = await show();
    await settle();
    expect(text()).toBe("visitor");
    expect(calls).toHaveLength(1);
    expect(document.cookie).not.toContain(MARK);
  });

  it("signup's one-time code opens the session, and nothing of it stays in the page", async () => {
    const { text } = await show();
    const { startOwnerSession } = await import("@app/lib/ownerSession");
    await act(async () => { await startOwnerSession("one-time-code"); });
    await settle();
    expect(calls[0]).toMatchObject({ url: "http://owner-api.test/api/account/session", init: { method: "POST", credentials: "include" } });
    expect(text()).toBe("سلمى");
    expect(document.cookie).toBe(MARK);
    expect(localStorage).toHaveLength(0);
  });

  it("a refused code leaves a visitor", async () => {
    const { startOwnerSession } = await import("@app/lib/ownerSession");
    await expect(startOwnerSession("used-already")).rejects.toThrow("401");
    expect(document.cookie).toBe("");
  });

  it("drops the owner's token an earlier version kept in this browser", async () => {
    localStorage.setItem("mizan.owner_session", "old-bearer-token");
    await import("@app/lib/ownerSession");
    expect(localStorage.getItem("mizan.owner_session")).toBeNull();
  });

  it("signing out goes through the panel, where the session ends", async () => {
    document.cookie = `${MARK}; Path=/`;
    const { signOutEverywhere } = await import("@app/features/session/SessionRoutes");
    signOutEverywhere();
    expect(document.cookie).not.toContain(MARK);
    expect(new URL(String(assign.mock.calls[0][0]), "http://localhost").pathname).toMatch(/\/signout$/);
  });

  it("an old panel tab's pass-through page goes to the panel, to a path inside it only", async () => {
    const { AdoptSession } = await import("@app/features/session/SessionRoutes");
    for (const [search, ends] of [["?next=%2Finvoices", "/invoices"], ["?next=%2F%5Cevil.example", "/"]]) {
      replace.mockReset();
      Object.assign(window.location, { search });
      const box = document.body.appendChild(document.createElement("div"));
      const r = createRoot(box);
      await act(async () => {
        r.render(<MemoryRouter initialEntries={["/session"]}><Routes><Route path="/session" element={<AdoptSession />} /></Routes></MemoryRouter>);
      });
      const to = new URL(String(replace.mock.calls[0][0]), "http://localhost");
      expect(to.href).not.toContain("evil");
      expect(to.pathname.endsWith(ends)).toBe(true);
      await act(async () => r.unmount());
    }
  });
});
