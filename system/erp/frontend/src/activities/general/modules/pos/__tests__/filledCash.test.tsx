// @vitest-environment jsdom
// The bug (31 Dec 2026): the payment window opens with the whole amount in the cash box; 50 more by a wallet read
// «الباقي للعميل: 50.00», and the cashier could have handed 50 out of the drawer.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn(), del: vi.fn() }));
vi.mock("@/lib/api", () => ({
  api, apiUrl: (p: string) => p, ApiError: class extends Error { status = 0; }, isUnreachable: () => false, openPrintDoc: vi.fn(), signOutSession: vi.fn(),
}));
vi.mock("@/stores/auth", () => {
  const state = { user: { id: "u1", full_name: "Hana Aly" }, tenant: null, can: () => true };
  return { useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
vi.mock("../offlineTill", async (real) => ({ ...(await real<object>()), syncCatalogue: async () => null, keptCatalogue: async () => null, freshCatalogue: async () => null }));
vi.mock("@app/lib/saleSync", async (real) => ({ ...(await real<object>()), checkout: async (_: unknown, __: boolean, send: () => Promise<unknown>) => ({ id: "1", recorded: await send() }) }));

import { ToastProvider } from "@/components/ui";
import PosPage from "../PosPage";

const CODE = "6221000000119";
const PRODUCT = { id: CODE, name: "كشف", barcode: CODE, unit: "قطعة", retail_price: "50.00", wholesale_price: "0", current_qty: "20" };
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-31T08:00:00Z" },
  "/products": { items: [PRODUCT] }, "/pos/settings": { values: {} }, "/customers": [], "/sales/discount-limit": { percent: "100" },
  "/wallets": [{ id: "w", name: "فودافون", type: "vodafone_cash", warehouse_id: null, balance: "0" }], "/settings/workspace-profile": { activity: "general", variants: {}, fields: {} },
};

beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: false, media: q, addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  api.get.mockImplementation(async (path: string) => (path.startsWith("/pos/scan/") ? { product: PRODUCT, qty: "1", available: "20" } : ANSWERS[path] ?? null));
  api.post.mockImplementation(async () => ({ id: "1", invoice_number: "INV-000009", total_amount: "50.00" }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear(); vi.clearAllMocks(); });

const click = async (el: HTMLElement) => { await act(async () => { fireEvent.click(el); }); };
const key = async (name: string) => { await act(async () => { fireEvent.keyDown(document.body, { key: name }); }); };
const paying = () => within(screen.getByRole("dialog", { name: "إتمام الدفع والمحاسبة" }));
const cash = () => paying().getAllByPlaceholderText<HTMLInputElement>("0.00")[0];
const change = () => paying().queryByText("الباقي للعميل:")?.nextSibling?.textContent ?? null;
const byWallet = (amount: string) => fireEvent.change(paying().getByLabelText("المبلغ"), { target: { value: amount } });

/** 50 on the bill, the payment window open, and a line for a wallet in it. */
async function toPay() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><PosPage /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/wallets")).toBe(true));
  const box = await screen.findByLabelText("بحث أو باركود");
  fireEvent.change(box, { target: { value: CODE } });
  fireEvent.keyDown(box, { key: "Enter" });
  await screen.findByRole("button", { name: "حذف الصنف" });
  await key("F2");
  await screen.findByRole("dialog", { name: "إتمام الدفع والمحاسبة" });
  expect(cash().value).toBe("50.00");
}
const another = () => click(paying().getByRole("button", { name: "+ إضافة دفعة" }));

it("a wallet added to what the till filled takes its place: no change is said, and none is recorded", async () => {
  await toPay();
  await another();
  byWallet("20");
  expect([cash().value, change()]).toEqual(["30.00", null]);
  byWallet("50");
  expect([cash().value, change()]).toEqual(["", null]);
  paying().getByText("المبلغ مسدد بالتمام");
  await click(paying().getByRole("button", { name: /تأكيد الفاتورة/ }));
  await waitFor(() => expect(api.post.mock.calls.filter(([path]) => path === "/sales")).toHaveLength(1));
  expect(api.post.mock.calls.find(([path]) => path === "/sales")![1]).toMatchObject({ paid_amount: "50.00", payments: [{ method: "wallet", amount: "50.00", wallet_id: "w" }] });
}, 60_000);

it("cash pressed by the cashier is cash in his hand: a note, or the keypad over what the till put there", async () => {
  await toPay();
  await another();
  byWallet("20");
  await click(paying().getByRole("button", { name: "100" }));
  expect([cash().value, change()]).toEqual(["100.00", "70.00 ج.م"]);
  await click(paying().getByRole("button", { name: "استلام المبلغ بالكامل" }));
  expect([cash().value, change()]).toEqual(["30.00", null]);
  for (const digit of ["4", "0"]) await click(paying().getByRole("button", { name: digit }));
  expect([cash().value, change()]).toEqual(["40", "10.00 ج.م"]);
}, 60_000);

it("a bill held and brought back starts again from what is due", async () => {
  await toPay();
  await another();
  byWallet("50");
  await click(paying().getByRole("button", { name: /إغلاق|Close/ }));
  await key("F4");
  await waitFor(() => expect(screen.queryByRole("button", { name: "حذف الصنف" })).toBeNull());
  await key("F4");
  await click(await screen.findByRole("button", { name: "استئناف" }));
  await screen.findByRole("button", { name: "حذف الصنف" });
  await key("F2");
  await screen.findByRole("dialog", { name: "إتمام الدفع والمحاسبة" });
  expect([cash().value, change()]).toEqual(["50.00", null]);
  await another();
  byWallet("35");
  expect([cash().value, change()]).toEqual(["15.00", null]);
}, 60_000);

it("a transfer names its bank account before the bill is confirmed, and a line with no amount stops nothing", async () => {
  ANSWERS["/safes"] = [{ id: "misr", name: "بنك مصر", safe_type: "bank" }, { id: "cib", name: "CIB", safe_type: "bank" }];
  const byBank = async (amount: string) => {
    await another();
    fireEvent.change(paying().getAllByRole("combobox")[0], { target: { value: "bank" } });
    await paying().findByLabelText("الحساب البنكي");
    byWallet(amount);
  };
  const confirm = () => paying().getByRole<HTMLButtonElement>("button", { name: /تأكيد الفاتورة/ });
  try {
    await toPay();
    await byBank("");
    expect(confirm().disabled).toBe(false);
    byWallet("50");
    expect(confirm().disabled).toBe(true);
    await click(paying().getByRole("button", { name: /إغلاق|Close/ }));
    await key("F4");
    await waitFor(() => expect(screen.queryByRole("button", { name: "حذف الصنف" })).toBeNull());
    await key("F4");
    await click(await screen.findByRole("button", { name: "استئناف" }));
    await screen.findByRole("button", { name: "حذف الصنف" });
    await key("F2");
    await screen.findByRole("dialog", { name: "إتمام الدفع والمحاسبة" });
    await byBank("50");
    expect(confirm().disabled).toBe(true);
    fireEvent.change(paying().getByLabelText("الحساب البنكي"), { target: { value: "cib" } });
    await click(confirm());
    await waitFor(() => expect(api.post.mock.calls.find(([path]) => path === "/sales")?.[1]).toMatchObject({ payments: [{ method: "bank", amount: "50.00", safe_id: "cib" }] }));
  } finally { delete ANSWERS["/safes"]; }
}, 60_000);
