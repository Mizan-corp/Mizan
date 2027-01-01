// @vitest-environment jsdom
// The bug (1 Jan 2027): the net cut as the till opens, and a scan at once. The branch was still being read, so its products were looked
// for under no branch: «لم تُحفظ أصناف هذا الفرع على الجهاز بعد», though they were there.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
const device = vi.hoisted(() => ({ kept: new Map<string, unknown>(), sales: [] as unknown[], held: null as Promise<void> | null, fails: (_: string): boolean => false }));
const Gone = vi.hoisted(() => class extends Error { status = 0; });
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { constructor(public status: number, message: string) { super(message); } },
  isUnreachable: (e: unknown) => e instanceof Gone, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state, subscribe: () => () => {} }) };
});
// The device's store, as slow as the test wants it.
vi.mock("@app/lib/deviceStore", async (real) => ({
  ...(await real<object>()),
  kvGet: async (key: string) => { await device.held; if (device.fails(key)) throw new Error("IndexedDB doesn't open"); return device.kept.get(key); },
  kvSet: async (key: string, value: unknown) => void device.kept.set(key, value), kvDelete: async (key: string) => void device.kept.delete(key),
  idb: async (store: string) => { await device.held; return store === "sale_queue" ? device.sales : []; },
}));

import { ToastProvider } from "@/components/ui";
import { noteConnection } from "@app/lib/connection";
import PosPage from "../PosPage";
import { readCart } from "../openCart";
import TillPage from "../screens/TillPage";

const product = (n: number) => ({
  id: `p${n}`, name: `صنف ${n}`, barcode: `710000000000${n}`, barcodes: [], code: null, unit: "قطعة", image_url: null,
  retail_price: `${n}0.00`, wholesale_price: "0", current_qty: "9", tracked: true, offer_sig: "s",
});
let answer: () => void;
let branch = "b0"; // another in each test: the till keeps the last one's products in its memory
beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: /1024/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  const gone = async () => { throw new Gone("no net"); };
  api.get.mockImplementation(gone);
  api.post.mockImplementation(gone);
  noteConnection(true);
  device.sales = [];
  device.fails = () => false;
  device.held = new Promise((done) => { answer = done; });
  branch = `b${Number(branch.slice(1)) + 1}`;
  device.kept = new Map<string, unknown>([
    ["u1|/stock/warehouses?{}", { value: [{ id: branch, name: "الفرع", mine: true }] }],
    [`u1|till:${branch}`, { at: "2027-01-01T01:30:00Z", warehouse_id: branch, stock_checked: true, scale: null, products: [1, 2, 3].map(product) }],
  ]);
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear(); vi.clearAllMocks(); });

const TILLS: [string, typeof PosPage, RegExp][] = [["today's till", PosPage, /^بحث أو باركود$/], ["the new till", TillPage, /^امسح أو ابحث$/]];
const scan = (box: HTMLElement, n: number) => { fireEvent.change(box, { target: { value: `710000000000${n}` } }); fireEvent.keyDown(box, { key: "Enter" }); };
const settle = (ms = 60) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const cart = () => (readCart<{ cart: { product: { id: string }; qty: string }[] }>("u1")?.bill.cart ?? []).map((l) => [l.product.id, l.qty]);
const open = (Page: typeof PosPage) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);

// The first here: a page reads the sales it keeps once, and the others would find them read.
it("what this device sold and hasn't sent is off the stock from the first scan", async () => {
  device.sales = [{ id: "s1", user_id: "u1", status: "waiting", savedAt: "2027-01-01T01:31:00Z", payload: { local_id: "s1", warehouse_id: branch, items: [{ product_id: "p1", qty: "8" }] } }];
  open(TillPage);
  scan(await screen.findByLabelText(/^امسح أو ابحث$/), 1);
  await act(async () => answer());
  await waitFor(() => expect(readCart<{ cart: { product: { current_qty: string } }[] }>("u1")?.bill.cart[0]?.product.current_qty).toBe("1"));
}, 60_000);

it.each(TILLS)("%s: scans made before the device has answered wait for it, and go in as they were scanned, each once", async (_, Page, label) => {
  open(Page);
  const box = await screen.findByLabelText(label);
  for (const n of [2, 1, 2, 3]) scan(box, n);
  await settle();
  expect([screen.queryByText(/لم تُحفظ/), cart()]).toEqual([null, []]);
  await act(async () => answer());
  await waitFor(() => expect(cart()).toHaveLength(3));
  await settle();
  expect(cart()).toEqual([["p2", "2"], ["p1", "1"], ["p3", "1"]]);
  expect(screen.queryByText(/لم تُحفظ/)).toBeNull();
}, 60_000);

it.each(TILLS)("%s: one scanned after them is answered as any other", async (_, Page, label) => {
  open(Page);
  const box = await screen.findByLabelText(label);
  scan(box, 1);
  await act(async () => answer());
  await waitFor(() => expect(cart()).toEqual([["p1", "1"]]));
  scan(box, 3);
  await waitFor(() => expect(cart()).toEqual([["p1", "1"], ["p3", "1"]]));
}, 60_000);

// What the device says is true: never kept, or not read.
it.each(TILLS)("%s: says they were never kept only when they weren't", async (_, Page, label) => {
  device.kept.delete(`u1|till:${branch}`);
  answer();
  open(Page);
  scan(await screen.findByLabelText(label), 1);
  expect((await screen.findAllByText(/ولم تُحفظ أصناف هذا الفرع على الجهاز بعد/)).length).toBeGreaterThan(0);
  cleanup();
  device.fails = (key) => key === `u1|till:${branch}`;
  open(Page);
  scan(await screen.findByLabelText(label), 2);
  expect((await screen.findAllByText(/والجهاز لم يقرأ الأصناف المحفوظة عليه/)).length).toBeGreaterThan(0);
}, 60_000);

it("the new till says it is still opening, and for how long that is so", async () => {
  open(TillPage);
  expect(await screen.findByText(/بنفتح أصناف الفرع/)).toBeTruthy();
  await act(async () => answer());
  await screen.findByText("أول صنف تمسحه هينزل هنا.");
}, 60_000);
