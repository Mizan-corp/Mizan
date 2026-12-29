import { describe, expect, it } from "vitest";
import { isWeight, twoReadings } from "../quantity";

describe("a comma that may be the decimal point or group the thousands", () => {
  it.each([["1,500", "1.5", "1500"], ["١٬٥٠٠", "1.5", "1500"], ["١,٥٠٠", "1.5", "1500"], ["12,250", "12.25", "12250"], [" 2,000 ", "2", "2000"]])(
    "«%s» is %s or %s", (typed, small, big) => expect(twoReadings(typed)).toEqual([small, big]));
  it.each(["0,500", "1.500", "1٫500", "1,5", "1,50", "1500", "1,500.5", "1,234,567", "1,2345", "", "abc", "-1,500"])(
    "«%s» isn't asked about", (typed) => expect(twoReadings(typed)).toBeNull());
});

it("knows a weight however it is written", () => {
  for (const unit of ["كجم", "كيلو", "كيلو جرام", "كيلوجرام", "جم", "طن", "KG", "kg."]) expect(isWeight(unit), unit).toBe(true);
  for (const unit of ["قطعة", "علبة", "لتر", "متر", "", null, undefined]) expect(isWeight(unit), String(unit)).toBe(false);
});
