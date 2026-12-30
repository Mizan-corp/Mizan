// @vitest-environment jsdom
// The ready discounts (5, 10, 15, 20%) offer only what this cashier can give on this sale as it is.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { D } from "@/lib/format";

vi.mock("@/lib/sound", () => ({ sound: { click: vi.fn(), error: vi.fn(), scan: vi.fn() } }));

import { WHOLE_SALE } from "../components/DiscountControl";
import { EditSheet } from "../components/till/EditSheet";
import type { CartItem, Till } from "../hooks/useTill";
import { type Discount, discountOf, lineAmount } from "../lib";

const item = (id: string, discount: Discount | null = null) =>
  ({ product: { id, name: id, unit: "قطعة", retail_price: "100", wholesale_price: "90", current_qty: null }, qty: "1", discount }) as unknown as CartItem;
const percent = (value: string): Discount => ({ kind: "percent", value });

function open(what: string, cart: CartItem[], maxDiscount: string, saleDiscount: Discount | null = null) {
  const lines = cart.map((i) => { const amount = lineAmount(i, "retail", false); return { name: i.product.name, code: null, amount, off: discountOf(i.discount, amount) }; });
  const goods = lines.reduce((s, l) => s.plus(l.amount.minus(l.off)), D(0));
  const till = {
    cart, maxDiscount, saleDiscount, discounts: true, mode: "retail", override: false, sums: { lines, goods, whole: discountOf(saleDiscount, goods) },
    setCart: vi.fn(), setQty: vi.fn(), setSaleDiscount: vi.fn(), inFractions: () => false, unitPrice: (i: CartItem) => D(i.product.retail_price),
  } as unknown as Till;
  render(<EditSheet till={till} what={what} onClose={vi.fn()} />);
  if (what !== WHOLE_SALE) fireEvent.click(screen.getByRole("tab", { name: "الخصم" }));
  return { till, ready: screen.queryAllByRole("button", { name: /^\d+%$/ }).map((b) => b.textContent) };
}

afterEach(cleanup);

describe("the ready discounts", () => {
  it.each([["100", ["5%", "10%", "15%", "20%"]], ["12", ["5%", "10%"]], ["3", []]])("up to the role's maximum: %s%%", (max, ready) => {
    expect(open(WHOLE_SALE, [item("a")], max).ready).toEqual(ready);
  });

  it("on the whole sale: less what its lines already have", () => {
    expect(open(WHOLE_SALE, [item("a", percent("10")), item("b", percent("10"))], "10").ready).toEqual([]);
    cleanup();
    expect(open(WHOLE_SALE, [item("a", percent("10")), item("b")], "10").ready).toEqual(["5%"]);
  });

  it("on a line: less what the whole sale already has", () => {
    expect(open("a", [item("a"), item("b")], "10", percent("10")).ready).toEqual([]);
  });

  it("typed over it: says why, and the sale keeps what it had", () => {
    const { till } = open(WHOLE_SALE, [item("a", percent("10")), item("b", percent("10"))], "10");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: /^تمام/ }));
    expect(screen.getByText("الخصم على الفاتورة أكبر من أقصى خصم لدورك (10%)")).toBeTruthy();
    expect(till.setSaleDiscount).not.toHaveBeenCalled();
  });
});
