import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { expect, it } from "vitest";
import { UNITS_EN, unitName } from "../unitName";

it("names Mizan's own units in English on an English screen, and leaves the shop's own", () => {
  expect(unitName(" كجم ", true)).toBe("kg");
  expect(unitName("عدد", true)).toBe("pcs");
  expect(unitName("كجم", false)).toBe("كجم");
  expect(unitName("شكارة", true)).toBe("شكارة");
  expect(unitName(null, true)).toBe("");
});

it("has the same names as the printed papers", () => {
  const sheet = readFileSync(resolve(__dirname, "../../../../../core/backend/app/platform/printing/sheet.py"), "utf8");
  const table = /^UNITS_EN = \{([^}]*)\}/m.exec(sheet)?.[1] ?? "";
  expect(Object.fromEntries([...table.matchAll(/"([^"]+)": "([^"]+)"/g)].map((m) => [m[1], m[2]]))).toEqual(UNITS_EN);
});
