// @vitest-environment jsdom
// Medicines a count put in stock with no expiry date, on both tills and at every size: sold with a word on their line, except a controlled one.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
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

const product = (id: string, name: string, current_qty: string, more: object) =>
  ({ id, name, barcode: id, unit: "علبة", retail_price: "45.00", wholesale_price: "0", current_qty, extra: {}, ...more });
const PRODUCTS = [
  product("11111111", "بنادول", "3", { undated_qty: "2" }),
  product("22222222", "ترامادول", "0", { needs_date_qty: "10", extra: { is_controlled: true } }),
];
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: PRODUCTS }, "/pos/settings": { values: { allow_price_override: true } }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "pharmacy", variants: { pos: "pharmacy" }, fields: { sale: [] } },
};

const NOTE = "تاريخ الصلاحية مش متسجّل، بص عليه على العلبة";
const NEW = "امسح أو ابحث";
const TILLS = [["the till", PosPage, "بحث أو باركود", null], ["the new till", TillPage, NEW, /1024/], ["on a tablet", TillPage, NEW, /768/], ["on a phone", TillPage, NEW, null]] as const;

afterEach(() => { cleanup(); localStorage.clear(); sessionStorage.clear(); vi.unstubAllGlobals(); }); // the open cart is in either

it.each(TILLS)("%s: the line asks to look at the box once those with a date are used up, and a controlled one stays off", async (_, Page, box, wide) => {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: !!wide?.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  api.get.mockImplementation(async (path: string) => {
    const scanned = path.startsWith("/pos/scan/") && PRODUCTS.find((p) => path.endsWith(p.id));
    return scanned ? { product: scanned, qty: "1", available: scanned.current_qty } : ANSWERS[path] ?? null;
  });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await screen.findByLabelText(box);
  const scan = async (code: string) => {
    const n = api.get.mock.calls.filter(([p]) => p === `/pos/scan/${code}`).length;
    fireEvent.change(screen.getByLabelText(box), { target: { value: code } });
    fireEvent.keyDown(screen.getByLabelText(box), { key: "Enter" });
    await waitFor(() => expect(api.get.mock.calls.filter(([p]) => p === `/pos/scan/${code}`).length).toBe(n + 1));
  };
  await scan("11111111");
  await waitFor(() => expect(screen.getAllByText("بنادول").length).toBeGreaterThan(0));
  expect(screen.queryByText(NOTE)).toBeNull(); // this one has its date
  await scan("11111111");
  expect(await screen.findByText(NOTE)).toBeTruthy();
  await scan("22222222");
  const why = "«ترامادول» مفيش منه حاجة تتباع في الفرع ده: الـ10 علب محتاجة رقم تشغيلة وتاريخ صلاحية. ما اتضافش للفاتورة. اكتبهم من صفحة الصيدلية، «التشغيلات والصلاحية».";
  expect(await screen.findByText(why)).toBeTruthy(); // said once
}, 30_000);
