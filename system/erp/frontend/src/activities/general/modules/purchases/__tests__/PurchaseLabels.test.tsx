// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), print: vi.fn(), can: vi.fn((_: string) => true) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: calls.get, post: calls.post } }));
vi.mock("@app/lib/documents", () => ({ printDocument: calls.print, receiptParams: () => ({ lang: "ar" }) }));
vi.mock("@/stores/auth", async (original) => {
  const real = await original<typeof import("@/stores/auth")>();
  const state = { ...real.useAuth.getState(), can: calls.can };
  return { ...real, useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});

import PurchaseOrderPage from "../screens/PurchaseOrderPage";

const LINE = { id: "l1", product_id: "p1", product_name: "ماوس", sku: null, unit: "قطعة", qty_ordered: "20", qty_received: "15", qty_remaining: "5", unit_cost: "1", current_cost: "1", notes: null };
const receipt = (n: number, qty: string) => ({ id: `r${n}`, receipt_number: `GRN-${n}`, seq: n, total: "1", tax_amount: "0", amount_paid: "0", safe_name: null, wallet_name: null,
  notes: null, created_by_name: null, created_at: "2026-12-28T10:00:00Z", items: [{ id: `i${n}`, product_id: "p1", product_name: "ماوس", qty, unit_cost: "1", batch_number: null, expiry_date: null, tax_amount: "0", net_amount: null }] });
const ORDER = { id: "o1", po_number: "PO-1", status: "partial", supplier_id: null, supplier_name: null, warehouse_id: "w", warehouse_name: "الفرع", amount_paid: "0", total: "1", notes: null,
  created_at: "2026-12-28T10:00:00Z", received_at: null, ordered_total: "1", prices_include_vat: null, items: [LINE], receipts: [receipt(1, "12"), receipt(2, "3")], payments: [], returns: [] };

const show = (order: object) => {
  calls.get.mockImplementation(async (path: string) => (path === "/purchases/o1" ? order : []));
  calls.post.mockResolvedValue({ items: [{ id: "p1", name: "ماوس", name_en: null, barcode: "6221001234563", sizes: ["38x25"] }] });
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/purchases/o1"]}><Routes><Route path="/purchases/:id" element={<PurchaseOrderPage />} /></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
};

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.clearAllMocks();
  calls.can.mockImplementation(() => true);
});

it("prints a receipt's labels, as many as that receipt brought", async () => {
  show(ORDER);
  const first = (await screen.findByText("GRN-1")).closest("div.rounded-xl") as HTMLElement;
  fireEvent.click(within(first).getByRole("button", { name: "ملصقات الباركود" }));
  fireEvent.click(await screen.findByRole("button", { name: "اطبع الملصقات (12)" }));
  expect(calls.print).toHaveBeenCalledWith("/inventory/labels/print", expect.objectContaining({ items: "p1:12" }));
});

it("offers all that came for an order received before receipts were kept, and nothing before anything came", async () => {
  show({ ...ORDER, status: "received", receipts: [] });
  fireEvent.click(await screen.findByRole("button", { name: "ملصقات الباركود" }));
  expect(await screen.findByRole("button", { name: "اطبع الملصقات (15)" })).toBeTruthy();
  cleanup();
  show({ ...ORDER, status: "draft", receipts: [], items: [{ ...LINE, qty_received: "0" }] });
  await screen.findByText("لم يُستلم شيء بعد");
  expect(screen.queryByRole("button", { name: "ملصقات الباركود" })).toBeNull();
});

it("isn't offered to who only reads purchases", async () => {
  calls.can.mockImplementation((perm: string) => perm !== "purchases");
  show(ORDER);
  await screen.findByText("GRN-1");
  expect(screen.queryByRole("button", { name: "ملصقات الباركود" })).toBeNull();
});

it("prints the order itself, in the language of the screen", async () => {
  show(ORDER);
  fireEvent.click(await screen.findByRole("button", { name: "طباعة الأمر" }));
  expect(calls.print).toHaveBeenLastCalledWith("/purchases/o1/document", { lang: "ar" });
});
