import { expect, it } from "vitest";
import { unitName } from "../unitName";

it("names Mizan's own units in English on an English screen, and leaves the shop's own", () => {
  expect(unitName(" كجم ", true)).toBe("kg");
  expect(unitName("عدد", true)).toBe("pcs");
  expect([unitName("علبة", true, "1.000"), unitName("علبة", true, 3), unitName("Piece", true, 1)]).toEqual(["box", "boxes", "pc"]);
  expect(unitName("كجم", false)).toBe("كجم");
  expect(unitName("شكارة", true)).toBe("شكارة");
  expect(unitName(null, true)).toBe("");
});
