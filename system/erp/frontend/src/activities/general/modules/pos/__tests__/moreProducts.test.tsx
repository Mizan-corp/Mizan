// @vitest-environment jsdom
// A search shows its first products only: when there are more, both tills say so, and only then.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/sound", async (real) => ({ ...(await real<object>()), sound: new Proxy({}, { get: () => () => {} }) }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";
import TillPage from "../screens/TillPage";

const CABLES = Array.from({ length: 41 }, (_, i) => ({ id: `p${i}`, name: `كابل ${i}`, barcode: null, unit: "قطعة", retail_price: "45.00", wholesale_price: "0", current_qty: "50", extra: {} }));
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" }, "/pos/settings": { values: {} },
  "/wallets": [], "/customers": [], "/sales/receipt/blank": { page: "", units: {}, words: {} }, "/sales/discount-limit": { percent: "50" },
  "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
};
const MORE = "فيه أصناف تاني، اكتب أكتر من الاسم";

beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  api.get.mockImplementation(async (path: string, q?: { search?: string }) => {
    if (path !== "/products") return ANSWERS[path] ?? null;
    const found = CABLES.filter((p) => p.name.includes(q?.search ?? ""));
    return { items: found.slice(0, 40), total: found.length };
  });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); sessionStorage.clear(); });

// «كابل 1» is in 11 names (all shown at today's till), «كابل 4» in 2.
it.each([["today's", PosPage, true, "كابل 1"], ["the new one at a counter", TillPage, true, "كابل 4"], ["the new one on a phone", TillPage, false, "كابل 4"]] as const)("%s", async (_, Page, wide, fewer) => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: wide && /1024|fine/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
  const box = await screen.findByLabelText(Page === PosPage ? /بحث أو باركود/ : "امسح أو ابحث");
  expect(screen.queryByText(MORE)).toBeNull();
  fireEvent.change(box, { target: { value: "كابل" } });
  expect(await screen.findByText(MORE)).toBeTruthy();
  fireEvent.change(box, { target: { value: fewer } });
  await waitFor(() => expect(screen.getAllByText(/^كابل/).every((x) => x.textContent!.startsWith(fewer))).toBe(true));
  expect(screen.queryByText(MORE)).toBeNull();
}, 30_000);
