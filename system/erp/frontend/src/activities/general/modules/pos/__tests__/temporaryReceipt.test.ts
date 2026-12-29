import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { D } from "@/lib/format";
import { type BlankReceipt, type Sold, soldFrom, soldParts, temporaryNumber } from "../temporaryReceipt";

// Written by the server's own parts (system/erp/backend/tests/test_print_receipt.py holds it to them).
const CASES = JSON.parse(readFileSync(join(__dirname, "../../../../../../../backend/tests/receipt_cases.json"), "utf8")) as
  { name: string; lang: "ar" | "en"; number: string; sold: Sold; html: string }[];
const PAPERS = readFileSync(join(__dirname, "../../../../../../../../core/backend/app/activities/general/modules/sales/services/papers.py"), "utf8");
const SHEET = readFileSync(join(__dirname, "../../../../../../../../core/backend/app/platform/printing/sheet.py"), "utf8");

/** The words as the server sends them, read from where it keeps them. */
function blank(lang: "ar" | "en"): BlankReceipt {
  const part = lang === "ar" ? PAPERS.slice(PAPERS.indexOf('"ar": {'), PAPERS.indexOf('"en": {')) : PAPERS.slice(PAPERS.indexOf('"en": {'));
  const word = (key: string) => new RegExp(`"${key}": "([^"]*)"`).exec(part)![1];
  const how = JSON.parse(/"how": (\{[^}]*\{wallet\}[^}]*\})/.exec(part)![1]) as Record<string, string>;
  const units = JSON.parse(/UNITS_EN = (\{[\s\S]*?\})/.exec(SHEET)![1]) as Record<string, string>;
  const said = Object.fromEntries(["temporary", "temporary_void", "gross", "subtotal", "less", "rounding", "vat", "total", "owed_by", "owed", "customer"].map((k) => [k, word(k)]));
  return {
    lang, width_mm: 80, currency: lang === "ar" ? "ج.م" : "EGP", units: lang === "en" ? units : {}, page: "<!--sold-->",
    words: { ...said, how, off: lang === "ar" ? "خصم" : "less", am: lang === "ar" ? "ص" : "AM", pm: lang === "ar" ? "م" : "PM" } as BlankReceipt["words"],
  };
}

describe("a temporary receipt", () => {
  it.each(CASES)("is written as the server writes it: $name", ({ lang, number, sold, html }) => {
    expect(soldParts(sold, number, blank(lang))).toBe(html);
  });

  it("has a number from the id the sale keeps on the server", () => {
    expect(temporaryNumber("4f2a91c7-1111-4222-8333-444455556666")).toBe("T-4F2A-91C7");
  });
});

describe("what it says of a sale", () => {
  const lines = [{ name: "أرز", qty: "2", unit: "كجم", price: "50", less: "5" }];
  const sums = { goods: D(95), whole: D(10), off: D(15), vat: { gross: D("96.90") } }; // 14% on top
  const paid = { due: D("96.50"), cash: D("96.50"), isCredit: false, onCredit: { owed: D(0) }, request: { wallet_id: null } };

  it("adds up: discounts, the VAT on top, the piastres dropped", () => {
    const s = soldFrom({ at: "2026-12-29T09:41:00Z", lines, sums, payment: paid });
    expect(s).toMatchObject({ less: "15.00", vat: "11.90", rounding: "0.40", total: "96.50", ways: [["cash", "96.50"]], owed: "0.00" });
    expect(D(100).minus(s.less).plus(s.vat).minus(s.rounding).eq(s.total)).toBe(true);
  });

  it("names how it was paid: one wallet, split, or the rest on credit", () => {
    const ways = (p: object) => { const { ways, owed } = soldFrom({ at: "", lines, sums, payment: { ...paid, ...p } }); return { ways, owed }; };
    expect(ways({ request: { wallet_id: "w" } }).ways).toEqual([["wallet", "96.50"]]);
    expect(ways({ request: { wallet_id: null, payments: [{ method: "cash", amount: "50.00" }, { method: "bank", amount: "46.50" }] } }).ways).toEqual([["cash", "50.00"], ["bank", "46.50"]]);
    const credit = { due: D("96.90"), isCredit: true, onCredit: { owed: D("66.90") } };
    expect(ways({ ...credit, cash: D(30) })).toEqual({ ways: [["cash", "30.00"]], owed: "66.90" });
    expect(ways({ ...credit, cash: D(0), onCredit: { owed: D("96.90") } })).toEqual({ ways: [], owed: "96.90" });
  });
});
