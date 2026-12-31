// @vitest-environment jsdom
// Goods with no price yet: what waits is on the purchases page with a way to each order, and its price is typed there.
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@/components/ui";

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
vi.mock("@/lib/api", async (original) => ({ ...(await original<typeof import("@/lib/api")>()), api: calls }));
import type { PurchaseDetail } from "../api";
import { PriceModal } from "../components/PriceModal";
import { WaitingForPrice } from "../components/WaitingForPrice";

const show = (what: ReactNode) => render(<QueryClientProvider client={new QueryClient()}><ToastProvider><MemoryRouter>{what}</MemoryRouter></ToastProvider></QueryClientProvider>);
const waits = (n: number) => ({ receipts: n, worth: "600.00", items: Array.from({ length: n }, (_, i) => ({ receipt_id: `r${i}`, purchase_id: `o${i}`, po_number: `PO-${i}`, receipt_number: `GRN-${i}`,
  supplier_name: "شركة الدلتا", warehouse_name: "الرئيسي", created_at: "2026-12-28T10:00:00Z", products: 2, worth: "200.00" })) });
const line = (id: string, name: string) => ({ id, product_name: name, unit: "عدد", receipt_number: "GRN-000001", qty: "10", held_cost: "60.00" });
const order = { id: "o1", po_number: "PO-000001", prices_include_vat: null, waiting: [line("w1", "كابل"), line("w2", "جراب")] } as unknown as PurchaseDetail;
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("says how many wait and their worth, with a way to each", async () => {
  calls.get.mockResolvedValue(waits(3));
  show(<WaitingForPrice />);
  expect((await screen.findByText("3 استلامات")).closest("summary")!.textContent).toMatch(/بضاعة سعرها لسه مش معروف: 3 استلامات محسوبة بـ .*600\.00/);
  expect(screen.getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/purchases/o0", "/purchases/o1", "/purchases/o2"]);
});

it("is closed when many wait, and not there when none does", async () => {
  calls.get.mockResolvedValue(waits(12));
  const { container } = show(<WaitingForPrice />);
  await screen.findByText("12 استلام");
  expect(container.querySelector("details")!.open).toBe(false);
  cleanup();
  calls.get.mockResolvedValue(waits(0));
  const none = show(<WaitingForPrice />);
  await waitFor(() => expect(calls.get).toHaveBeenCalledTimes(2));
  expect(none.container.querySelector("details")).toBeNull();
});

it("sends the prices typed and leaves the others waiting", async () => {
  calls.get.mockResolvedValue({ vat_registered: false });
  calls.post.mockResolvedValue({ receipt_number: "GRN-000002" });
  const onClose = vi.fn();
  show(<PriceModal order={order} onClose={onClose} />);
  const save = screen.getByRole("button", { name: "سجّل السعر" }) as HTMLButtonElement;
  expect(save.disabled).toBe(true);
  fireEvent.change(screen.getByLabelText("سعر كابل"), { target: { value: "x" } });
  expect(document.getElementById(save.getAttribute("aria-describedby")!)!.textContent).toBe("تكلفة «كابل» غير صحيحة");
  fireEvent.change(screen.getByLabelText("سعر كابل"), { target: { value: "٦٦" } });
  expect(screen.getByText(/660\.00/)).toBeTruthy();
  fireEvent.click(save);
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(calls.post).toHaveBeenCalledWith("/purchases/o1/prices", expect.objectContaining({ items: [{ item_id: "w1", unit_cost: "66" }] }));
});
