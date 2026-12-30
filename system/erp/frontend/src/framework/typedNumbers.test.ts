// One reader of typed numbers: readAmount (@/lib/format). Each form that read them by itself saved "33,5" as 335.
import { expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

const ERP = resolve(__dirname, "..");
const FILES = readdirSync(ERP, { recursive: true, withFileTypes: true })
  .filter((f) => f.isFile() && /\.tsx?$/.test(f.name) && !/\.test\.tsx?$/.test(f.name))
  .map((f) => join(f.parentPath, f.name))
  .map((f) => ({ name: relative(ERP, f).replaceAll("\\", "/"), code: readFileSync(f, "utf8") }));
const having = (what: RegExp, but: string[] = []) => FILES.filter((f) => what.test(f.code) && !but.includes(f.name)).map((f) => f.name);

const READS_ITSELF = /\[٠-٩\]|٠١٢٣٤٥٦٧٨٩|\\u0660|0x0?660|parseFloat\(/;
/** Not amounts (phones, search, ids), or not moved yet. This list only gets shorter. */
const ALLOWED = [
  "activities/general/modules/website/WebsiteSubmissions.tsx",   // phones
  "activities/healthcare/modules/clinic/vitals.ts",
  "framework/settings/search.ts",                                // search words
  "lib/barcodeReader.ts",                                        // codes
  "lib/phone.ts",                                                // phones
  "platform/site/simple/wizardModel.ts",                         // phones
];

it("no form turns typed text into a number by itself", () => {
  expect(having(READS_ITSELF, ALLOWED), "read it with readAmount (@/lib/format)").toEqual([]);
});

it('no number is typed in a type="number" box', () => {
  // The browser drops the comma as it is typed: "1,5" days were saved as 15. And "٣٣" is nothing at all, so the form can't say what is wrong.
  expect(having(/<(?:Input|input)\b(?:[^<>]|=>)*?\stype=(["']|\{["'])number/), "use AmountInput (@app/components/AmountInput), with places={0} for a whole number").toEqual([]);
});

/** Where the box is read by the module's own function, which calls readAmount. */
const READ_BESIDE = [
  "activities/general/modules/pos/PosPage.tsx",                   // pos/lib.ts, pos/money.ts
  "activities/general/modules/pos/components/AmountBox.tsx",
  "activities/general/modules/pos/components/BuyerDetails.tsx",   // a national ID
  "activities/general/modules/pos/components/DiscountControl.tsx",
  "activities/general/modules/pos/components/PriceField.tsx",
  "activities/general/modules/pos/components/PriceNow.tsx",
  "activities/general/modules/pos/components/QuantityField.tsx",
  "activities/general/modules/pos/components/ShiftCount.tsx",
  "activities/general/modules/pos/components/ShiftDialogs.tsx",
  "activities/general/modules/pos/components/till/EditSheet.tsx", // till/edit.ts
  "activities/general/modules/pos/screens/ShiftsPage.tsx",
  "activities/general/modules/reporting/screens/ReportsPage.tsx", // a year
  "activities/general/modules/sales/screens/SalesPage.tsx",       // returnItems, sales/lib.ts
  "activities/healthcare/modules/clinic/components/EncounterDialog.tsx", // vitals.ts
  "framework/settings/SettingRow.tsx",                            // toValue, settings/data.ts
  "platform/site/simple/Delivery.tsx",                            // deliveryModel.ts
  "platform/site/simple/edit/BackorderCard.tsx",                  // days
  "platform/site/simple/edit/Products.tsx",                       // parsePrice, editModel.ts
  "platform/site/simple/edit/Sheets.tsx",
  "integrations/eta_einvoice/screens/EtaSetupPage.tsx",           // the tax authority's activity code
];

it("a screen with a number box reads it with readAmount", () => {
  const boxes = having(/inputMode=(["']|\{[^}]*["'])(decimal|numeric)/, READ_BESIDE);
  const read = having(/\b(readAmount|readSignedAmount|readQuantity|parseNumber|amountProblem)\(/);
  expect(boxes.filter((f) => !read.includes(f)), "read it with readAmount, or draw it with AmountInput").toEqual([]);
});
