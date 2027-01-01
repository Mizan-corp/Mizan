// @vitest-environment jsdom
// An English reader's purchase order: its page, its form, receiving and returning, with no Arabic but the shop's own names.
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterAll, afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import { addErpStrings } from "@app/lib/erpStrings";

const calls = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: calls.get } }));
vi.mock("@/stores/auth", async (original) => {
  const real = await original<typeof import("@/stores/auth")>();
  const state = { ...real.useAuth.getState(), can: () => true };
  return { ...real, useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
addErpStrings({ "المطلوب": "To pay", "الصنف": "Item" }); // the till came first
import PurchaseOrderPage from "../screens/PurchaseOrderPage";

const AT = "2026-12-28T10:00:00Z", MOUSE = { product_id: "p1", product_name: "ماوس", product_name_en: "Mouse", unit: "عدد", unit_cost: "50" };
const order = (status: string) => ({
  id: "o1", po_number: "PO-1", status, supplier_id: "s", supplier_name: "Delta", warehouse_id: "w", warehouse_name: "Main", created_by_name: "Mona", amount_paid: "20", total: "100", tax_amount: "14", notes: null,
  created_at: AT, received_at: null, ordered_total: "200", prices_include_vat: null, invoice_image_url: "/uploads/i.jpg",
  items: [{ ...MOUSE, id: "i1", sku: null, qty_ordered: "4", qty_received: "2", qty_remaining: "2", current_cost: "50", notes: null }],
  receipts: status === "draft" ? [] : [{ id: "r1", receipt_number: "GR-1", seq: 1, total: "100", tax_amount: "14", amount_paid: "20", safe_name: "Drawer", wallet_name: null, notes: null, created_by_name: "Mona", created_at: AT,
    items: [{ ...MOUSE, id: "l1", qty: "2", batch_number: "B7", expiry_date: "2027-05-01", tax_amount: "0", net_amount: null }, { ...MOUSE, id: "l2", qty: "3", batch_number: null, expiry_date: null, tax_amount: "0", net_amount: "0.00" }] }],
  waiting: status !== "partial" ? [] : [{ id: "w1", product_name: "ماوس", product_name_en: "Mouse", unit: "عدد", receipt_number: "GR-2", qty: "3", held_cost: "40" }],
  payments: status === "draft" ? [] : [{ id: "m1", type: "debit", amount: "100", reference_doc: "x", notes: "فاتورة مشتريات — استلام GR-1", method: null, created_at: AT, safe_name: null, wallet_name: null },
    { id: "m2", type: "credit", amount: "20", reference_doc: "x", notes: "دفعة عند الاستلام GR-1", method: "cash", created_at: AT, safe_name: "Drawer", wallet_name: null },
    ...["مرتجع مشتريات", "الباقي من بضاعة اتستلمت قبل اختيار المورد", "سعر بضاعة اتستلمت قبل ما يتعرف GR-3"].map((notes, n) => ({ id: `n${n}`, type: "credit", amount: "5", reference_doc: "x", notes, method: null, created_at: AT, safe_name: null, wallet_name: null }))],
  returns: status === "draft" ? [] : [{ id: "t1", return_number: "RT-1", total: "50", tax_amount: "0", refund_amount: "10", notes: null, created_at: AT, created_by_name: "Mona" }],
});
let status = "partial";
/** The app sets the page's language with its own; money and dates read it there. */
const speak = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); document.documentElement.lang = locale; };
beforeEach(() => {
  speak("en");
  calls.get.mockImplementation(async (path: string) => (path === "/purchases/o1" ? order(status)
    : path === "/purchases/o1/returns" ? { returnable: [{ ...MOUSE, received: "2", returned: "0", returnable: "2", unit_tax: "0" }] } : []));
});
afterEach(cleanup);
afterAll(() => speak("ar"));

const open = async (as: string) => {
  status = as;
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider>
    <MemoryRouter initialEntries={["/purchases/o1"]}><Routes><Route path="/purchases/:id" element={<PurchaseOrderPage />} /></Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
  await screen.findByText("PO-1");
};
/** Every word and label there, read as a person or a screen reader does. */
const arabic = (at: Element) => {
  const said = [...at.querySelectorAll("*")].flatMap((e) => [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent ?? "").concat(["aria-label", "placeholder", "title"].map((a) => e.getAttribute(a) ?? "")));
  return [...new Set(said.filter((s) => /[\u0600-\u06FF]/.test(s)))];
};
const dialog = () => screen.findByRole("dialog");

it.each(["draft", "partial", "received", "cancelled"])("the page of a %s order has no Arabic of ours", async (as) => {
  await open(as);
  expect(arabic(document.body)).toEqual([]);
  expect(screen.getAllByText("Ordered").length).toBeGreaterThan(0);
  expect(screen.queryByText("To pay")).toBeNull();
  if (as === "partial") expect(document.body.textContent).toContain("Purchase invoice, delivery GR-1");
  if (as === "partial") expect(screen.getAllByText("Priced after they arrived")).toHaveLength(1);
});

it.each([["draft", /^Edit$/], ["partial", /^Receive the rest$/], ["partial", /^Return to supplier$/], ["partial", /^Type the price$/], ["draft", /^Cancel$/], ["draft", /^Delete$/], ["partial", /^Close without the rest$/]])("on a %s order, what %s opens has none either", async (as, name) => {
  await open(as);
  fireEvent.click(screen.getByRole("button", { name }));
  const box = await dialog();
  await waitFor(() => expect(box.querySelector("[data-slot=skeleton]")).toBeNull());
  if (!/Cancel|Delete|Close/.test(String(name))) await within(box).findAllByText("Mouse");
  expect(arabic(box)).toEqual([]);
});

it("the same page in Arabic is as it was", async () => {
  speak("ar");
  await open("partial");
  for (const word of ["المطلوب", "إذونات الاستلام", "ماوس"]) expect(screen.getAllByText(word).length).toBeGreaterThan(0);
  expect(document.body.textContent).toContain("فاتورة مشتريات — استلام GR-1");
});

it("on a phone the products are cards that say what each number is", async () => {
  const width = vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(358);
  await open("partial");
  const card = within(await screen.findByRole("list", { name: /Products|Items/ })).getByRole("listitem");
  for (const said of [/^Mouse/, /Ordered4/, /Received2/, /Left[a-z ]*2/, /50\.00/]) expect(card.textContent).toMatch(said);
  expect(screen.queryByRole("columnheader", { name: "Ordered" })).toBeNull();
  width.mockRestore();
});

it("cancelling an order offers a way back that isn't called cancel too", async () => {
  await open("draft");
  fireEvent.click(screen.getByRole("button", { name: /^Cancel$/ }));
  const box = await dialog();
  expect(within(box).getByRole("button", { name: "Cancel the order" })).toBeTruthy();
  expect(within(box).getByRole("button", { name: "Back" })).toBeTruthy();
  expect(within(box).queryByRole("button", { name: "Cancel" })).toBeNull();
});
