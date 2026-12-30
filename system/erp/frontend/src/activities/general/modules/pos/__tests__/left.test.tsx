// @vitest-environment jsdom
// What the new till says is left of a product, on what was looked for, on a line and under the keypad.
import { renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { useI18nStore } from "@/i18n";
import { useErpText } from "@app/lib/erpStrings";
import { leftText } from "../components/till/left";
import type { Product } from "../hooks/useTill";
import { TILL_WORDS } from "../tillStrings";

const drug = (current_qty: string | null, more: Partial<Product> = {}) =>
  ({ id: "a", name: "شراب", barcode: null, code: null, unit: "علبة", retail_price: "10", wholesale_price: "9", image_url: null, current_qty, ...more }) as Product;
const say = (p: Product, locale: "ar" | "en" = "ar") => {
  useI18nStore.setState({ locale });
  const { result } = renderHook(() => useErpText(TILL_WORDS));
  return ([undefined, "found", "line"] as const).map((where) => leftText(p, result.current, where).replace(/[\u2066-\u2069]/g, ""));
};
afterEach(() => useI18nStore.setState({ locale: "ar" }));

describe("what is left", () => {
  it("is said in the product's own unit, shorter on a line that asks for more", () => {
    expect(say(drug("8.000"))).toEqual(["المتاح 8 علب", "متاح 8 علب", "المتاح 8 بس"]);
    expect(say(drug("0"))).toEqual(["خلصان من الفرع ده", "خلصان", "خلصان من الفرع ده"]);
    expect(say(drug(null))).toEqual(["", "", ""]);
  });

  it("keeps the number before a unit the shop typed, in the screen's own direction", () => {
    const own = drug("28.000", { unit: "كرتونة 24" }), raw = (locale: "ar" | "en") => { useI18nStore.setState({ locale }); return leftText(own, renderHook(() => useErpText(TILL_WORDS)).result.current); };
    expect(raw("en")).toBe("\u206628 × \u2068كرتونة 24\u2069\u2069 in stock");
    expect(raw("ar")).toBe("المتاح \u206728 × \u2068كرتونة 24\u2069\u2069");
  });

  it("names what is expired or on hold beside it", () => {
    const some = drug("8.000", { expired_qty: "3.000", held_qty: "0" });
    expect(say(some)).toEqual(["المتاح 8 علب، و3 علب صلاحيتها منتهية", "متاح 8 علب، و3 علب صلاحيتها منتهية", "المتاح 8 علب، و3 علب صلاحيتها منتهية"]);
    expect(say(some, "en")[0]).toBe("8 boxes in stock, and 3 expired");
    const none = "العلبتين صلاحيتهم منتهية", all = drug("0", { expired_qty: "2" });
    expect(say(all)).toEqual([`مفيش منه حاجة تتباع في الفرع ده: ${none}`, none, `مفيش منه حاجة تتباع في الفرع ده: ${none}`]);
    expect(say(all, "en")).toEqual(["None of it can be sold in this branch: 2 expired", "2 expired", "None of it can be sold in this branch: 2 expired"]);
  });
});
