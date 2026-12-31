// The sums of a table's bill paid by several people: whole pounds each, and the last one takes what is left with its piastres.
import type Decimal from "decimal.js";
import { D } from "@/lib/format";
import type { Order, OrderLine } from "./ordersApi";

type Dish = Pick<OrderLine, "id" | "qty" | "price" | "due" | "covered">;
/** How many units of each line are his. */
export type His = Record<string, number>;

const min = (a: Decimal, b: Decimal) => (a.lt(b) ? a : b);

export const leftOf = (o: Pick<Order, "total" | "already_paid">) => D(o.total).minus(o.already_paid);

/** One of a dish is shared in twelfths, so that quarters, thirds and halves add up; several of it are counted whole. */
export const isMany = (x: Dish) => D(x.qty).gt(1) && D(x.qty).isInteger();
export const unitsIn = (x: Dish) => (isMany(x) ? D(x.qty).toNumber() : 12);
/** The units nobody has paid for. */
export const freeOf = (x: Dish) => {
  const left = D(x.qty).minus(x.covered);
  return Math.max(0, isMany(x) ? left.floor().toNumber() : left.div(x.qty).times(12).round().toNumber());
};
/** Those units as a quantity: all that is free is exactly what is left. */
export const qtyOf = (x: Dish, units: number) => (units === freeOf(x) ? D(x.qty).minus(x.covered) : isMany(x) ? D(units) : D(x.qty).times(units).div(12)).toDecimalPlaces(3, 1).toString();
const FRACTIONS = [6, 4, 3], SAID = [0, 3, 4, 6, 8, 9];
/** What may be picked of one dish: all that is free, then the parts that leave a part with a name. */
export const partsOf = (x: Dish) => [freeOf(x), ...FRACTIONS.filter((n) => n < freeOf(x) && SAID.includes(freeOf(x) - n))];

/** What those units cost on the menu. */
export const priceOf = (x: Dish, units: number) => D(x.price).times(x.qty).times(units).div(unitsIn(x));

export interface Share {
  amount: Decimal;
  /** Nobody pays after him: he takes all that is left. */
  last: boolean;
  /** His dishes on the menu, and what they come to on the bill. */
  menu: Decimal; dishes: Decimal;
  /** His dishes come to more than what is left: someone before him paid by amount. */
  cut: boolean;
}

export function byDish(o: Order, his: His): Share {
  const lines = o.lines.filter((x) => x.state !== "cancelled"), left = leftOf(o);
  const sum = (of: (x: OrderLine, n: number) => Decimal) => lines.reduce((s, x) => s.plus(his[x.id] ? of(x, his[x.id]) : 0), D(0));
  const menu = sum(priceOf), dishes = sum((x, n) => D(x.due).times(n).div(unitsIn(x))).toDecimalPlaces(6).floor();
  const all = menu.gt(0) && lines.every((x) => (his[x.id] ?? 0) === freeOf(x));
  const amount = all ? left : min(menu.gt(0) && dishes.lt(1) ? D(1) : dishes, left);
  return { amount, last: menu.gt(0) && amount.gte(left), menu, dishes, cut: !all && dishes.gt(left) };
}

/** What each of `people` pays of what is left; the last one pays `end`. */
export function evenly(left: Decimal, people: number): { each: Decimal; end: Decimal } {
  const each = people > 1 ? left.div(people).floor() : left;
  return { each, end: left.minus(each.times(people - 1)) };
}
/** No more people than there are pounds. */
export const mostPeople = (left: Decimal) => Math.max(1, Math.min(50, left.floor().toNumber()));
