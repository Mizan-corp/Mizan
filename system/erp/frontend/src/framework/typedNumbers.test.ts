// One reader of typed numbers: readAmount (@/lib/format). Each form that read them by itself saved "33,5" as 335.
import { expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join, relative, resolve } from "node:path";

const ERP = resolve(__dirname, "..");
const READS_ITSELF = /\[٠-٩\]|٠١٢٣٤٥٦٧٨٩|\\u0660|0x0?660|parseFloat\(/;
/** Not amounts (phones, search, ids), or not moved yet. This list only gets shorter. */
const ALLOWED = [
  "activities/general/modules/storefront/StorefrontAdminPage.tsx", // number boxes of the old store page
  "activities/general/modules/website/WebsiteSubmissions.tsx",   // phones
  "activities/healthcare/modules/healthcare_clinic/vitals.ts",
  "framework/settings/search.ts",                                // search words
  "lib/barcodeReader.ts",                                        // codes
  "lib/phone.ts",                                                // phones
  "platform/site/simple/wizardModel.ts",                         // phones
];

it("no form turns typed text into a number by itself", () => {
  const found = readdirSync(ERP, { recursive: true, withFileTypes: true })
    .filter((f) => f.isFile() && /\.tsx?$/.test(f.name) && !/\.test\.tsx?$/.test(f.name))
    .map((f) => join(f.parentPath, f.name))
    .filter((f) => READS_ITSELF.test(readFileSync(f, "utf8")))
    .map((f) => relative(ERP, f)).filter((f) => !ALLOWED.includes(f));
  expect(found, "read it with readAmount (@/lib/format)").toEqual([]);
});
