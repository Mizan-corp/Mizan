import { describe, expect, it } from "vitest";
import { clockOf, currentMonth, type HrSettings, monthName, nextMonth, settingsForm, settingsPayload, shiftHours } from "../lib";

const form = {
  days_in_month: "26", paid_leave_days: "4", grace_period_minutes: "10", late_penalty_multiplier: "2", missing_checkout_penalty_hours: "2",
  day_start_hour: "5", default_shift_start_hour: "09:30", default_shift_end_hour: "21:00", weekend_day: "4",
  apply_missing_checkout_penalty: true, overtime_enabled: true, weekend_paid: false,
};

describe("settingsPayload", () => {
  it("types the form as the server takes it", () => {
    expect(settingsPayload(form)).toEqual({
      days_in_month: 26, paid_leave_days: 4, grace_period_minutes: 10, late_penalty_multiplier: "2", missing_checkout_penalty_hours: "2",
      day_start_hour: 5, default_shift_start_hour: "09:30", default_shift_end_hour: "21:00", weekend_day: 4,
      apply_missing_checkout_penalty: true, overtime_enabled: true, weekend_paid: false,
    });
  });
  it("refuses values out of range or not whole", () => {
    expect(settingsPayload({ ...form, days_in_month: "32" })).toBeNull();
    expect(settingsPayload({ ...form, paid_leave_days: "1.5" })).toBeNull();
    expect(settingsPayload({ ...form, day_start_hour: "" })).toBeNull();
    expect(settingsPayload({ ...form, weekend_day: "7" })).toBeNull();
    expect(settingsPayload({ ...form, late_penalty_multiplier: "1.5" })).not.toBeNull();
  });
});

describe("whether the shop records attendance", () => {
  const saved: HrSettings = {
    records_attendance: null, days_in_month: 26, paid_leave_days: 4, grace_period_minutes: 10, late_penalty_multiplier: "2", missing_checkout_penalty_hours: "2",
    apply_missing_checkout_penalty: true, overtime_enabled: true, weekend_paid: true, weekend_day: 4, day_start_hour: 5,
    default_shift_start_hour: "09:00", default_shift_end_hour: "21:00",
  };
  it("isn't decided by saving something else", () => {
    expect(settingsForm(saved).records_attendance).toBe("");
    expect(settingsPayload(settingsForm(saved))?.missing_checkout_penalty_hours).toBe("2");
    expect(settingsPayload(settingsForm(saved))).not.toHaveProperty("records_attendance");
    expect(settingsPayload(settingsForm({ ...saved, records_attendance: true }))?.records_attendance).toBe(true);
  });
  it("leaves the attendance rules as they were saved when it doesn't", () => {
    expect(settingsPayload({ ...settingsForm(saved), records_attendance: "no", days_in_month: "x" })).toEqual({ records_attendance: false });
  });
});

describe("the deduction rules", () => {
  const saved = {
    records_attendance: null, days_in_month: 26, paid_leave_days: 4, grace_period_minutes: null, late_penalty_multiplier: null, missing_checkout_penalty_hours: null,
    day_start_hour: 5, default_shift_start_hour: null, default_shift_end_hour: null, weekend_day: 4,
    apply_missing_checkout_penalty: false, overtime_enabled: true, weekend_paid: true,
  } satisfies HrSettings;
  const rules = (p: Partial<HrSettings> | null) => [p?.grace_period_minutes, p?.late_penalty_multiplier, p?.missing_checkout_penalty_hours, p?.apply_missing_checkout_penalty];

  it("stay empty until the shop sets them, and saving something else sets none", () => {
    const shown = settingsForm(saved);
    expect([shown.grace_period_minutes, shown.late_penalty_multiplier, shown.missing_checkout_penalty_hours]).toEqual(["", "", ""]);
    const sent = settingsPayload({ ...shown, weekend_day: "5" });
    expect(rules(sent)).toEqual([null, null, null, false]);
    expect([sent?.default_shift_start_hour, sent?.default_shift_end_hour]).toEqual([null, null]);
  });
  it("are saved without the answers the payroll will ask for", () => {
    const sent = settingsPayload(settingsForm({ ...saved, days_in_month: null, paid_leave_days: null }));
    expect(sent).not.toBeNull();
    expect(sent).not.toHaveProperty("days_in_month");
    expect(sent).not.toHaveProperty("paid_leave_days");
  });
  it("are what the shop typed", () => {
    expect(rules(settingsPayload({ ...settingsForm(saved), late_penalty_multiplier: "1", missing_checkout_penalty_hours: "2" }))).toEqual([null, "1", "2", true]);
    expect(settingsPayload({ ...settingsForm(saved), late_penalty_multiplier: "11" })).toBeNull();
  });
  it("take a default shift only with both its hours", () => {
    expect(settingsPayload({ ...settingsForm(saved), default_shift_start_hour: "09:30" })).toBeNull();
    expect(settingsPayload({ ...settingsForm(saved), default_shift_start_hour: "09:30", default_shift_end_hour: "17:30" })?.default_shift_end_hour).toBe("17:30");
  });
  it("show no hours for a missed punch the shop turned off", () => {
    expect(settingsForm({ ...saved, missing_checkout_penalty_hours: "2" }).missing_checkout_penalty_hours).toBe("");
    expect(settingsForm({ ...saved, missing_checkout_penalty_hours: "2", apply_missing_checkout_penalty: true }).missing_checkout_penalty_hours).toBe("2");
  });
});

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
