// @vitest-environment jsdom
// The shift reached the server and its answer was lost, so the till kept it as opened on the device. Sent later under
// another id it would be a second shift, with the same opening cash.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const savePendingShift = vi.hoisted(() => vi.fn(async () => undefined));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => true, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), savePendingShift }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";
import TillPage from "../screens/TillPage";

const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": null, "/products": { items: [] },
  "/pos/settings": { values: {} }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "retail", variants: {}, fields: { sale: [] } },
};

afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); localStorage.clear(); });

/** The new till's page, at a counter. */
const wide = () => vi.stubGlobal("matchMedia", (q: string) => ({ matches: /1024/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));

it.each([
  ["the till", PosPage, "تأكيد فتح الوردية والبدء"], ["the new till", TillPage, "افتح الوردية"],
])("%s: a shift whose answer was lost is kept with the id it went out with", async (_, Page, confirm) => {
  if (Page === TillPage) wide();
  api.get.mockImplementation(async (path: string) => ANSWERS[path] ?? null);
  api.post.mockRejectedValue(new Error("no answer"));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
  if (Page === PosPage) fireEvent.click((await screen.findAllByRole("button", { name: /فتح الآن/ }))[0]!);
  fireEvent.click(await screen.findByRole("button", { name: confirm }));
  await waitFor(() => expect(savePendingShift).toHaveBeenCalledTimes(1));
  const [, sent] = api.post.mock.calls.find(([path]) => path === "/shifts/open")!;
  expect(sent.local_id).toMatch(/^[0-9a-f-]{36}$/);
  expect(savePendingShift).toHaveBeenCalledWith(expect.objectContaining({ local_id: sent.local_id, warehouse_id: "b" }));
}, 30_000);
