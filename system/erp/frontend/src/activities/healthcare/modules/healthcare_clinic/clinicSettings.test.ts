import { describe, expect, it } from "vitest";
import { defaultSlot, hasWards } from "./clinicSettings";

const DENTAL = { healthcare_clinic: { slot_minutes: 30, default_departments: ["DENT"], wards: false } };

describe("a new roster's slot", () => {
  it("is the activity's default when it sets one (a dental clinic: 30 minutes)", () => {
    expect(defaultSlot(DENTAL)).toBe("30");
  });

  it("is 15 minutes otherwise, or when the value is out of range", () => {
    expect(defaultSlot(undefined)).toBe("15");
    expect(defaultSlot({ pos: { sell_unit: "box" } })).toBe("15");
    expect(defaultSlot({ healthcare_clinic: { slot_minutes: 1 } })).toBe("15");
    expect(defaultSlot({ healthcare_clinic: { slot_minutes: "30" } })).toBe("15");
  });
});

describe("the clinic's wards", () => {
  it("are there unless the activity says the clinic has none", () => {
    expect(hasWards(undefined)).toBe(true);
    expect(hasWards({ pos: { sell_unit: "box" } })).toBe(true);
    expect(hasWards({ healthcare_clinic: { patient_access: "team" } })).toBe(true);
    expect(hasWards(DENTAL)).toBe(false);
  });
});
