// @vitest-environment jsdom
// The trial or the plan ended: the new till sells nothing, and leads to where the sales this device still has get their shift.
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const now = vi.hoisted(() => ({ waiting: [] as object[], may: ["pos", "shifts:own"] }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: (perm: string) => perm.split("|").some((p) => now.may.includes(p)) };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null, freshCatalogue: async () => null }));
vi.mock("@app/lib/access", async (real) => ({ ...(await real<object>()), useAccess: () => ({ trial: false, ends_at: null, pays: false, ended: "paid" }) }));
vi.mock("@app/lib/saleSync", async (real) => ({
  ...(await real<object>()),
  useSaleQueue: () => ({ sending: false, mine: now.waiting, waiting: now.waiting, failed: [], others: [], otherwise: [], unfinished: [] }),
}));

import { ToastProvider } from "@/components/ui";
import TillPage from "../screens/TillPage";

const SHIFT = { id: "s", started_at: "2026-12-29T08:00:00Z" };
const waiting = (why: object, branch = "b") => [{ id: "1", status: "waiting", ...why, payload: { local_id: "1", warehouse_id: branch }, summary: { cash: "50", lines: [] } }];

async function open(at: string, shift: object | null) {
  const answers: Record<string, unknown> = {
    "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": shift, "/products": { items: [] }, "/pos/settings": { values: {} },
    "/wallets": [], "/customers": [], "/sales/discount-limit": { percent: "0" }, "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
  };
  api.get.mockImplementation(async (path: string) => answers[path] ?? null);
  vi.stubGlobal("matchMedia", (q: string) => ({
    matches: at === "counter" ? /1024/.test(q) : at === "tablet" ? /768/.test(q) : false, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {},
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><TillPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByText("البيع متوقف");
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/shifts/current")).toBe(true));
}
const TO_OPEN = "افتح وردية عشان تتبعت", TO_CLOSE = "اقفل الوردية";

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); Object.assign(now, { waiting: [], may: ["pos", "shifts:own"] }); });

describe.each(["counter", "tablet", "phone"])("the plan ended (%s)", (at) => {
  it("a sale here waits for a shift: he is led to open one", async () => {
    now.waiting = waiting({ needs_shift: true });
    await open(at, null);
    expect((await screen.findByText(TO_OPEN)).closest("a")!.getAttribute("href")).toMatch(/\/shifts$/);
    expect(screen.queryByText(TO_CLOSE)).toBeNull();
    expect(screen.getAllByRole("button", { name: /محفوظة/ })).toHaveLength(1); // the list of them, once
  }, 30_000);

  it("his shift is still open: he is led to close it", async () => {
    now.waiting = waiting({});
    await open(at, SHIFT);
    expect((await screen.findByText(TO_CLOSE)).closest("a")!.getAttribute("href")).toMatch(/\/shifts$/);
    expect(screen.queryByText(TO_OPEN)).toBeNull();
  }, 30_000);
});

it.each([
  ["a sale that waits for the renewal", { needs_renewal: true }, "b", ["pos", "shifts:own"]],
  ["a sale of another branch", { needs_shift: true }, "c", ["pos", "shifts:own"]],
  ["who may not open one", { needs_shift: true }, "b", ["pos"]],
])("no shift is offered for %s", async (_, why, branch, may) => {
  Object.assign(now, { waiting: waiting(why, branch), may });
  await open("counter", null);
  await new Promise((r) => setTimeout(r, 50));
  expect(screen.queryByText(TO_OPEN)).toBeNull();
}, 30_000);
