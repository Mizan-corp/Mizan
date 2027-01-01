// @vitest-environment jsdom
// What the cashier reads after a page went away while a sale was being recorded.
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { QueuedSale } from "@app/lib/offline";

const { told, takeBack, tellBackInCart } = vi.hoisted(() => ({ told: vi.fn(), takeBack: vi.fn(), tellBackInCart: vi.fn(async () => {}) }));
vi.mock("@app/lib/saleSync", () => ({ told, tellBackInCart, refreshQueue: vi.fn(), sendWaiting: vi.fn(() => new Promise(() => {})) }));
vi.mock("@app/lib/offline", () => ({ takeBack }));
vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), error: vi.fn(), scan: vi.fn() } }));

import { UnfinishedSale } from "../components/UnfinishedSale";

const sale = (over: Partial<QueuedSale>): QueuedSale => ({
  id: "s", savedAt: "2026-12-28T10:00:00Z", status: "waiting", unfinished: true, payload: { local_id: "s", warehouse_id: "w", shift_id: null, items: [] },
  summary: { total: "45.00", cash: "45.00", customer: null, lines: [{ name: "لمبة", qty: "1", unit: "قطعة" }] }, ...over,
});

const onBack = vi.fn();
const show = (s: QueuedSale) => render(<UnfinishedSale sale={s} onBack={onBack} onPrint={vi.fn()} />);
const recorded = sale({ status: "recorded", recorded: { id: "x", invoice_number: "INV-7" } });

afterEach(() => { cleanup(); vi.clearAllMocks(); });

describe("a sale found unfinished", () => {
  it("recorded: says its number, and only its own button closes it", () => {
    show(recorded);
    const dialog = screen.getByRole("dialog", { name: "البيعة اتسجّلت" });
    expect(dialog.textContent).toContain("INV-7");
    expect(dialog.textContent).toContain("45.00 ج.م");
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(["فهمت", "طباعة الإيصال"]);
    // Prevented, so the focus stays on the button and Enter still works.
    expect(fireEvent.mouseDown(dialog.parentElement!)).toBe(false);
    expect(told).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "فهمت" }));
    expect(told).toHaveBeenCalledWith("s");
  });

  it("recorded, and paid another way than it was kept: it says so with its number", () => {
    show(sale({ status: "recorded", recorded: { id: "x", invoice_number: "INV-7", before: { items: 1, customer: null, missing: [], paid: [{ method: "credit", amount: "45.00" }] } },
      payload: { local_id: "s", warehouse_id: "w", shift_id: null, customer_id: null, is_credit: false, payment_method: "cash", wallet_id: null, paid_amount: "45.00", items: [] } }));
    const says = screen.getByRole("dialog", { name: "البيعة اتسجّلت" }).textContent!;
    expect(says).toContain("INV-7");
    expect(says).toMatch(/اتسجّلت قبل كده مدفوعة: \u2068على الحساب\u2069 45\.00.*اللي كان محفوظ هنا: \u2068كاش\u2069 45\.00/);
  });

  it("a scan doesn't close it: its Enter isn't the cashier's", () => {
    show(recorded);
    const button = screen.getByRole("button", { name: "فهمت" });
    for (const key of "6221000000022") fireEvent.keyDown(button, { key });
    expect(fireEvent.keyDown(button, { key: "Enter" })).toBe(false); // prevented
  });

  it("not known yet: no button to go on with", () => {
    show(sale({}));
    expect(screen.getByRole("dialog", { name: "بنتأكد من آخر بيعة" })).toBeTruthy();
    expect(screen.queryAllByRole("button")).toEqual([]);
  });

  it("a line that hangs: kept on the device within 10 seconds, and a later answer still shows", () => {
    vi.useFakeTimers();
    try {
      const view = show(sale({}));
      act(() => { vi.advanceTimersByTime(10_000); });
      expect(screen.getByRole("dialog", { name: "البيعة محفوظة على الجهاز ده" })).toBeTruthy();
      expect(screen.getByRole("button", { name: "فهمت" })).toBeTruthy();
      view.rerender(<UnfinishedSale sale={recorded} onBack={onBack} onPrint={vi.fn()} />);
      expect(screen.getByRole("dialog", { name: "البيعة اتسجّلت" }).textContent).toContain("INV-7");
    } finally { vi.useRealTimers(); }
  });

  it("refused: says why, and puts it back in the cart", async () => {
    const refused = sale({ status: "failed", error: "المخزون غير كافي" });
    takeBack.mockResolvedValue(refused);
    show(refused);
    expect(screen.getByRole("status").textContent).toBe("المخزون غير كافي");
    fireEvent.click(screen.getByRole("button", { name: "رجّع الأصناف للسلة" }));
    await waitFor(() => expect(onBack).toHaveBeenCalledWith(refused));
    expect(tellBackInCart).toHaveBeenCalledWith(refused); // and it is written down
  });
});
