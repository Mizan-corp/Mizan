// @vitest-environment jsdom
// Deleting the supplier's invoice scan from a purchase order: asked first, and only for who may buy.
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const calls = vi.hoisted(() => ({ get: vi.fn(), del: vi.fn(), can: vi.fn((_: string) => true) }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: { get: calls.get, del: calls.del } }));
vi.mock("@/stores/auth", async (original) => {
  const real = await original<typeof import("@/stores/auth")>();
  const state = { ...real.useAuth.getState(), can: calls.can };
  return { ...real, useAuth: Object.assign((sel?: (s: typeof state) => unknown) => (sel ? sel(state) : state), { getState: () => state }) };
});
import PurchaseOrderPage from "../screens/PurchaseOrderPage";

let scan: string | null;
beforeEach(() => {
  scan = "/uploads/inv.jpg";
  calls.can.mockImplementation(() => true);
  calls.get.mockImplementation(async (path: string) => (path !== "/purchases/o1" ? [] : { id: "o1", po_number: "PO-1", status: "received", supplier_id: null, supplier_name: null, warehouse_id: "w",
    warehouse_name: "الفرع", amount_paid: "0", total: "1", notes: null, created_at: "2026-12-28T10:00:00Z", received_at: null, ordered_total: "1", prices_include_vat: null, items: [], receipts: [], payments: [],
    returns: [], invoice_image_url: scan }));
  calls.del.mockImplementation(async () => { scan = null; });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); });
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ToastProvider>
  <MemoryRouter initialEntries={["/purchases/o1"]}><Routes><Route path="/purchases/:id" element={<PurchaseOrderPage />} /></Routes></MemoryRouter></ToastProvider></QueryClientProvider>);

it("asks before it deletes the scan, and then has none", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "امسح الصورة" }));
  const asked = await screen.findByRole("dialog");
  expect(within(asked).getByText("الصورة هتتمسح ومش هترجع. أمر الشراء وحساب المورد زي ما هما.")).toBeTruthy();
  expect(calls.del).not.toHaveBeenCalled();
  fireEvent.click(within(asked).getByRole("button", { name: "امسح الصورة" }));
  await screen.findByText("لم تُرفع بعد");
  expect(calls.del.mock.calls).toEqual([["/purchases/o1/invoice-image"]]);
  await waitFor(() => expect(screen.queryByRole("button", { name: "امسح الصورة" })).toBeNull());
});

it("isn't offered to who only reads purchases", async () => {
  calls.can.mockImplementation(() => false);
  show();
  await screen.findByText("عرض الملف المرفوع");
  expect(screen.queryByRole("button", { name: "امسح الصورة" })).toBeNull();
});
