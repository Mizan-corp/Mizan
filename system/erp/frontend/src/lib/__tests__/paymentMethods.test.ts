// A way of paying has one name on every screen, and every screen that lists the ways knows the card. The server's lists,
// papers and files are held by system/erp/backend/tests/test_payment_methods.py.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import "@app/activities/general/modules/finance/financeStrings";
import "@app/activities/general/modules/pos/posStrings";
import "@app/activities/general/modules/pos/shiftStrings";
import "@app/activities/general/modules/repairs/repairsStrings";
import "@app/activities/general/modules/reporting/reportsStrings";
import "@app/activities/general/modules/sales/salesStrings";
import { METHOD_LABEL } from "@app/activities/general/modules/reporting/lib";
import { paymentLabel } from "@app/activities/general/modules/sales/lib";
import { erpText } from "../erpStrings";

const NAMES: Record<string, [string, string]> = {
  cash: ["كاش", "Cash"], bank: ["تحويل بنكي", "Bank transfer"], card: ["كارت", "Card"], cheque: ["شيك", "Cheque"], wallet: ["محفظة", "Wallet"],
};
/** Lists that leave the card out, each with its reason. */
const WITHOUT_CARD = new Set([
  "activities/general/modules/pos/PosPage.tsx", // the till's own buttons: they get the card with the new till
]);

const src = fileURLToPath(new URL("../..", import.meta.url));
const files = (dir: string): string[] => readdirSync(dir).flatMap((f) => {
  const p = join(dir, f);
  return statSync(p).isDirectory() ? (f === "__tests__" ? [] : files(p)) : /\.tsx?$/.test(f) && !/\.test\.|Strings\.ts$/.test(f) ? [p] : [];
});
const sources = files(join(src, "activities")).map((p) => ({ file: relative(src, p).replaceAll("\\", "/"), text: readFileSync(p, "utf8") }));

describe("the names of the ways to pay", () => {
  it("are the same in every list of them, with the card in each", () => {
    let lists = 0;
    for (const { file, text } of sources) {
      for (const [list] of text.matchAll(/\{[^{}]*\bcheque:\s*"[^"]*"[^{}]*\}/g)) {
        lists++;
        for (const [method, [ar]] of Object.entries(NAMES)) expect(list, `${file}: ${method}`).toMatch(new RegExp(`\\b${method}:\\s*"${ar}"`));
      }
      for (const [cheque, card] of [['case "cheque"', 'case "card"'], ['value="cheque"', 'value="card"']]) {
        if (!text.includes(cheque)) continue;
        lists++;
        expect(text.includes(card), file).toBe(!WITHOUT_CARD.has(file));
      }
    }
    expect(lists).toBeGreaterThanOrEqual(6);
  });

  it("are said in both languages", () => {
    for (const [method, [ar, en]] of Object.entries(NAMES)) {
      expect(erpText("en", ar)).toBe(en);
      expect(METHOD_LABEL[method]).toBe(ar);
      expect(paymentLabel({ payment_method: method, is_credit: false })).toBe(ar);
    }
  });
});
