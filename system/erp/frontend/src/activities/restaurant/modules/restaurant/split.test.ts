import { expect, it } from "vitest";
import { D } from "@/lib/format";
import type { Order } from "./ordersApi";
import { byDish, evenly, freeOf, mostPeople, partsOf, qtyOf } from "./split";

const line = (id: string, qty: string, price: string, covered = "0", due?: string) => ({ id, qty, price, covered, due: due ?? D(qty).times(price).toFixed(2), state: "handed" });
const table = (lines: ReturnType<typeof line>[], more: Partial<Order> = {}) => ({ lines, total: lines.reduce((s, x) => s.plus(x.due), D(0)).toFixed(2), already_paid: "0", shares: [], ...more }) as unknown as Order;

it("gives each the same whole pounds, and the rest to the last", () => {
  const { each, end } = evenly(D("1045"), 4);
  expect([each.toString(), end.toString()]).toEqual(["261", "262"]);
  expect(evenly(D("100.75"), 3).end.toString()).toBe("34.75");
  expect(evenly(D("100.75"), 1).each.toString()).toBe("100.75");
  expect(mostPeople(D("3.50"))).toBe(3);
});

it("shares one dish in parts that always add up, and counts several whole", () => {
  expect(partsOf(line("a", "1", "520"))).toEqual([12, 6, 4, 3]);
  expect(partsOf(line("a", "1", "520", "0.25"))).toEqual([9, 6, 3]);
  const third = line("a", "1.000", "520", "0.333");
  expect([freeOf(third), qtyOf(third, 8), qtyOf(third, 4)]).toEqual([8, "0.667", "0.333"]);
  expect([freeOf(line("b", "3", "30", "1")), qtyOf(line("b", "3", "30", "1"), 1)]).toEqual([2, "1"]);
  expect(freeOf(line("b", "2", "30", "3"))).toBe(0); // some of it was cancelled after it was paid
});

it("puts the discount and the VAT on his dishes, and never asks for more than is left", () => {
  const bill = table([line("kofta", "1", "520", "0", "474.24"), line("rice", "3", "30", "0", "82.08")]);
  const one = byDish(bill, { kofta: 3, rice: 1 });
  expect([one.menu.toString(), one.amount.toString(), one.last, one.cut]).toEqual(["160", "145", false, false]);
  const all = byDish(bill, { kofta: 12, rice: 3 });
  expect([all.amount.toFixed(2), all.last]).toEqual(["556.32", true]);
  const late = byDish({ ...bill, already_paid: "300" }, { kofta: 12 });
  expect([late.amount.toFixed(2), late.dishes.toString(), late.last, late.cut]).toEqual(["256.32", "474", true, true]);
  expect(byDish(bill, {}).amount.toString()).toBe("0");
});
