// @vitest-environment jsdom
// A doctor's prescription number that is on another invoice: said before the money is taken, on both tills, and the cashier goes on or
// corrects it. It never stops a sale: with no answer from the server, nothing is asked.
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";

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
import TillPage from "../screens/TillPage";

const RX = "6221000000119";
const PRODUCT = { id: RX, name: "مضاد", barcode: RX, unit: "علبة", retail_price: "45.00", wholesale_price: "0", current_qty: "20", extra: { requires_prescription: true } };
const field = (key: string, label: string, label_en: string) => ({ key, label, label_en, type: "text" });
const ANSWERS: Record<string, unknown> = {
  "/stock/warehouses": [{ id: "b", name: "الفرع", mine: true }], "/shifts/current": { id: "s", started_at: "2026-12-29T08:00:00Z" },
  "/products": { items: [PRODUCT] }, "/pos/settings": { values: {} }, "/customers": [], "/wallets": [], "/sales/discount-limit": { percent: "0" },
  "/settings/workspace-profile": { activity: "pharmacy", variants: { pos: "pharmacy" }, fields: { sale: [
    field("rx_number", "رقم الروشتة", "Number"), field("doctor_name", "الطبيب", "Doctor"), field("patient_name", "المريض", "Patient"),
  ] } },
};

let used: () => Promise<unknown>;
beforeEach(() => {
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: /1024/.test(q), addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {} }));
  api.get.mockImplementation(async (path: string) => (path.startsWith("/pos/scan/") ? { product: PRODUCT, qty: "1", available: "20" }
    : path === "/pharmacy/prescriptions/used" ? used() : ANSWERS[path] ?? null));
  api.post.mockImplementation(async () => ({ id: "1", invoice_number: "INV-000009", total_amount: "45.00" }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); localStorage.clear(); vi.clearAllMocks(); useI18nStore.setState({ locale: "ar" }); });

const sales = () => api.post.mock.calls.filter(([path]) => path === "/sales");
const write = (label: RegExp, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = async (el: HTMLElement) => { await act(async () => { fireEvent.click(el); }); };
const plain = (el: HTMLElement) => el.textContent!.replace(/[\u2060\u2066-\u2069]/g, "");

/** A medicine on the bill of either till, its prescription written, and what confirms the payment. */
async function toPay(Page: typeof PosPage, confirm: RegExp) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ToastProvider><Page /></ToastProvider></MemoryRouter></QueryClientProvider>);
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path === "/settings/workspace-profile")).toBe(true));
  const box = await screen.findByRole("textbox", { name: /باركود|barcode/i });
  fireEvent.change(box, { target: { value: RX } });
  fireEvent.keyDown(box, { key: "Enter" });
  await waitFor(() => expect(api.get.mock.calls.some(([path]) => path.startsWith("/pos/scan/"))).toBe(true));
  await act(async () => { await new Promise((r) => setTimeout(r, 50)); });
  if (!screen.queryByLabelText(/^رقم الروشتة|^Number/)) fireEvent.keyDown(document.body, { key: "F2" });
  await screen.findByLabelText(/^رقم الروشتة|^Number/);
  write(/^الطبيب|^Doctor/, "د. سمير"); write(/^المريض|^Patient/, "منى"); write(/^رقم الروشتة|^Number/, "1");
  return () => click(screen.getByRole("button", { name: confirm }));
}

const TILLS = [["the till of today", PosPage, /تأكيد الفاتورة/], ["the new till", TillPage, /^تم الدفع|^Paid/]] as const;

it.each(TILLS)("%s asks, and the cashier corrects the number or goes on", async (_, Page, name) => {
  used = async () => ({ invoice_number: "INV-000007", at: "2026-12-28T10:00:00Z" });
  const confirm = await toPay(Page, name);
  await confirm();
  let asked = await screen.findByRole("dialog", { name: "رقم الروشتة ده اتكتب قبل كده" });
  expect(plain(asked)).toContain("الرقم 1 مكتوب لنفس الطبيب على الفاتورة INV-000007 بتاريخ 28 ديسمبر 2026.");
  expect(api.get).toHaveBeenCalledWith("/pharmacy/prescriptions/used", { number: "1", doctor: "د. سمير" }, expect.anything());
  await click(within(asked).getByRole("button", { name: "صحّح الرقم" }));
  await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText(/^رقم الروشتة/)));
  expect(sales()).toHaveLength(0);

  await confirm(); // it was right after all
  asked = await screen.findByRole("dialog", { name: "رقم الروشتة ده اتكتب قبل كده" });
  await click(within(asked).getByRole("button", { name: "كمّل البيع" }));
  await waitFor(() => expect(sales()).toHaveLength(1));
  expect((sales()[0][1] as { extra: object }).extra).toEqual({ rx_number: "1", doctor_name: "د. سمير", patient_name: "منى" });
}, 60_000);

it.each(TILLS)("%s sells without a question when the server has none, or doesn't answer", async (_, Page, name) => {
  used = async () => { throw new Error("timeout"); };
  await (await toPay(Page, name))();
  await waitFor(() => expect(sales()).toHaveLength(1));
  expect(screen.queryByRole("dialog", { name: "رقم الروشتة ده اتكتب قبل كده" })).toBeNull();
}, 60_000);
