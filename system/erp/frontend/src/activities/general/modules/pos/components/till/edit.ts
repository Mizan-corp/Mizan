import type Decimal from "decimal.js";

import { D, money } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import type { CartItem, Till } from "../../hooks/useTill";
import { type Discount, discountOf, lineAmount, listedPrice, overLimit, readDiscount, readQty } from "../../lib";
import { amountTyped, UNREAD } from "../../money";
import "../../posStrings";
import { TILL_WORDS } from "../../tillStrings";

export type Part = "qty" | "off" | "price";

interface Reading {
  /** The line as it would be. None for the discount on the whole sale. */
  next: CartItem | null;
  /** What the discount is taken off, and what it takes. */
  of: Decimal;
  less: Decimal;
  /** Why it can't be kept, in the cashier's words; "" when it can. */
  why: string;
  /** It can't be kept because «1,500» may be 1.5 (TwoReadings asks). */
  asks: boolean;
  keep: () => void;
}

/** What is typed for a line, or for the discount on the whole sale (`i` null): one reading for the phone's sheet and
 * the tablet's keypad. */
export function useEdit(till: Till, i: CartItem | null) {
  const { t, tf, en } = useErpText(TILL_WORDS);
  const { cart, setQty, setCart, inFractions, unitPrice, mode, override, discounts, maxDiscount, saleDiscount, setSaleDiscount, sums } = till;
  const was = i ? i.discount : saleDiscount;
  const start = (part: Part): string => (part === "qty" ? i?.qty ?? "" : part === "off" ? was?.value ?? "" : i ? unitPrice(i).toString() : "");

  function read(part: Part, kind: Discount["kind"], text: string): Reading {
    const qty = i && part === "qty" ? readQty(text, inFractions(i.product)) : null;
    const off = part === "off" ? readDiscount(text, kind) : null;
    const typed = i && part === "price" ? amountTyped(text) : null;
    // The product's own price typed back is no price of the line's: it follows wholesale and retail again.
    const price = typed?.value && !D(typed.value).eq(listedPrice(i!.product, mode)) ? typed.value : undefined;
    const next: CartItem | null = i && {
      ...i, ...(qty && "qty" in qty ? { qty: qty.qty } : {}), ...(off && "discount" in off ? { discount: off.discount } : {}), ...(typed ? { price } : {}),
    };
    const of = next ? lineAmount(next, mode, override) : sums.goods;
    const less = next ? discountOf(next.discount, of) : off && "discount" in off ? discountOf(off.discount, of) : sums.whole;
    // The maximum is for the whole sale too: 10% off each line leaves nothing to take off the total.
    const overAll = () => {
      const lines = sums.lines.map((l, at) => (i && cart[at].product.id === i.product.id ? { ...l, amount: of, off: less } : l));
      const goods = lines.reduce((s, l) => s.plus(l.amount.minus(l.off)), D(0));
      return overLimit(lines, i ? discountOf(saleDiscount, goods) : less, maxDiscount)?.name === null;
    };
    const most = discountOf({ kind: "percent", value: maxDiscount }, of);
    let why = "";
    const asks = !!qty && "issue" in qty && qty.issue === "two";
    if (asks) why = t("تقصد كام؟");
    else if (qty && "issue" in qty) why = qty.issue === "whole" ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name: i!.product.name, unit: unitName(i!.product.unit, en, 1) }) : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر");
    else if (i && part === "price" && !typed) why = t(UNREAD);
    else if (price && !override && D(price).lt(listedPrice(i!.product, mode))) why = tf("بتبدأ من {price}. السعر الأقل من كده محتاج صلاحية.", { price: money(listedPrice(i!.product, mode)) });
    else if (off && "issue" in off) why = t("اكتب خصمًا صحيحًا: مبلغ، أو نسبة حتى 100%");
    else if (off && less.gt(most)) why = tf("أقصى خصم ليك {max}%، يعني {most} هنا", { max: maxDiscount, most: money(most) });
    else if (off && less.gt(discountOf(was, of)) && overAll()) why = tf("الخصم على الفاتورة أكبر من أقصى خصم لدورك ({max}%)", { max: maxDiscount });
    const keep = () => {
      if (!i) { if (off && "discount" in off) setSaleDiscount(off.discount); }
      else if (qty) { if ("qty" in qty && !D(qty.qty).eq(i.qty)) setQty(i.product, qty.qty); }
      else setCart((c) => c.map((x) => (x.product.id === i.product.id ? { ...x, discount: next!.discount, price: next!.price } : x)));
    };
    return { next, of, less, why, asks, keep };
  }

  const parts: [Part, string][] = i ? [["qty", t("الكمية")], ...(discounts || i.discount ? [["off", t("الخصم")] as [Part, string]] : []), ...(override || i.product.price_from ? [["price", t("السعر")] as [Part, string]] : [])] : [];
  return { was, start, read, parts };
}
