import { describe, expect, it } from "vitest";
import { clockOf, currentMonth, monthName, nextMonth, shiftHours } from "../lib";

describe("shiftHours", () => {
  it("counts the minutes as the payroll does, overnight shifts included", () => {
    expect(shiftHours("09:00", "17:00")).toBe(8);
    expect(shiftHours("09:30", "17:00")).toBe(7.5);
    expect(shiftHours("22:15", "06:00")).toBe(7.75);
    expect(shiftHours("22:00", "06:00")).toBe(8);
    expect(shiftHours("09:00", "09:00")).toBe(24);
  });
});

describe("dates", () => {
  it("names a month, and knows the one after it", () => {
    expect([monthName(1, false), monthName(11, false), monthName(12, true)]).toEqual(["يناير", "نوفمبر", "December"]);
    expect(["2026-08", "2026-09", "2026-12"].map(nextMonth)).toEqual(["2026-09", "2026-10", "2027-01"]);
  });

  it("reads the stored wall-clock time", () => {
    expect(clockOf("2025-02-03T08:30:00+00:00")).toBe("08:30");
    expect(clockOf(null)).toBe("—");
  });
  it("takes the month in Egypt", () => {
    expect(currentMonth(new Date("2026-01-31T23:30:00Z"))).toBe("2026-02");
  });
});
