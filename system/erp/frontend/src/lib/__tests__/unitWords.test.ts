// What a branch can sell of a product and what it can't, in the product's own unit: the server's words, on the same cases.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import { D } from "@/lib/format";
import { unitName } from "../unitName";
import { nothingToSell, quantity, stockWords } from "../unitWords";

const CASES: [string, string, string, string, string][] = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../../core/backend/tests/unit_words.json"), "utf8"));

describe("the stock of a product", () => {
  it.each(CASES)("%s %s, %s expired and %s held", (left, unit, expired_qty, held_qty, said) => {
    expect(stockWords(D(left), unit, { expired_qty, held_qty }, false)).toBe(said);
  });

  it("names the controlled ones that wait for their batch and date", () => {
    const drug = { expired_qty: "0", needs_date_qty: "10" };
    expect(stockWords(D(2), "علبة", drug, false)).toBe("المتاح علبتين، و10 علب محتاجة رقم تشغيلة وتاريخ صلاحية");
    expect(stockWords(D(0), "شريط", { needs_date_qty: "1" }, false)).toBe("مفيش منه حاجة تتباع في الفرع ده: الشريط محتاج رقم تشغيلة وتاريخ صلاحية");
    expect(stockWords(D(2), "box", drug, true)).toBe("available: 2 box, and 10 with no batch number or expiry date yet");
    expect(nothingToSell("0", drug)).toBe(true);
  });

  it("is a sentence of its own with the product's name, in either language", () => {
    const drug = { expired_qty: "3.000", held_qty: "0" };
    expect(stockWords(D(8), "علبة", drug, false, "شراب")).toBe("المتاح من «شراب» في الفرع ده: 8 علب، و3 علب صلاحيتها منتهية");
    expect(stockWords(D(0), "علبة", drug, false, "شراب")).toBe("«شراب» مفيش منه حاجة تتباع في الفرع ده: الـ3 علب صلاحيتها منتهية");
    expect(stockWords(D(8), "box", drug, true, "Syrup")).toBe("“Syrup” available in this branch: 8 box, and 3 expired");
    expect(stockWords(D(0), "box", drug, true, "Syrup")).toBe("None of “Syrup” can be sold in this branch: 3 expired");
    expect(stockWords(D(8), "box", drug, true)).toBe("available: 8 box, and 3 expired");
  });

  it("is in English on an English screen when the unit is one of ours, and as typed when it is the shop's", () => {
    const said = [["20", "قطعة"], ["1", "قطعة"], ["200", " علبة "], ["3", "Piece"], ["2.5", "كجم"], ["2", "كرتونة 24"], ["5", "شريط"], ["4", "عدد"]].map(([n, unit]) => quantity(D(n), unit, true));
    expect(said).toEqual(["20 pcs", "1 pc", "200 boxes", "3 pcs", "2.5 kg", "2 × \u2068كرتونة 24\u2069", "5 شريط", "4"]);
    expect([unitName("قطعة", true, 1), unitName("عدد", true, 3), unitName("قطعة", false, 3), quantity(D("2.5"), "كجم", false)]).toEqual(["pc", "pcs", "قطعة", "2.5 كجم"]);
  });
});
