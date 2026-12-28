import { describe, expect, it } from "vitest";
import { days, money, offeredSectors, paidState, trialState } from "@app/lib/format";

describe("Arabic day counts", () => {
  it.each([
    [1, "يوم واحد"],
    [2, "يومان"],
    [3, "3 أيام"],
    [10, "10 أيام"],
    [11, "11 يومًا"],
    [30, "30 يومًا"],
    [-3, "3 أيام"],
  ])("%i → %s", (n, text) => expect(days(n)).toBe(text));
});

describe("trial states", () => {
  it("unknown, ended, the last day, few days left, plenty left", () => {
    expect(trialState(null)).toEqual({ text: "فترة تجريبية", tone: "info" });
    expect(trialState(-2)).toEqual({ text: "انتهت التجربة منذ يومين", tone: "bad" });
    expect(trialState(0)).toEqual({ text: "انتهت التجربة", tone: "bad" }); // less than a day ago
    expect(trialState(1)).toEqual({ text: "آخر يوم في التجربة", tone: "warn" });
    expect(trialState(3)).toEqual({ text: "متبقٍ 3 أيام من التجربة", tone: "warn" });
    expect(trialState(12).tone).toBe("info");
  });
});

describe("paid period", () => {
  it("nothing to say until the last week; read-only once ended", () => {
    expect(paidState(null)).toBeNull();
    expect(paidState(8)).toBeNull();
    expect(paidState(7)).toEqual({ text: "ينتهي الاشتراك خلال 7 أيام", tone: "warn", ended: false });
    expect(paidState(2)?.text).toBe("ينتهي الاشتراك خلال يومين");
    expect(paidState(1)).toEqual({ text: "آخر يوم في الاشتراك", tone: "warn", ended: false });
    expect(paidState(0)).toMatchObject({ tone: "bad", ended: true });
    expect(paidState(-3)).toMatchObject({ tone: "bad", ended: true });
  });
});

describe("money", () => {
  it("whole pounds, Latin digits", () => {
    expect(money(1250.4)).toBe("1,250 ج.م");
    expect(money(null)).toBe("0 ج.م");
  });
});

describe("activities a new workspace can pick", () => {
  it("only what sign-up offers, and none before that list has loaded", () => {
    expect(offeredSectors(undefined)).toEqual([]);
    expect(offeredSectors(["pharmacy", "retail"]).map(([v]) => v)).toEqual(["retail", "pharmacy"]);
    expect(offeredSectors(["retail"])).toEqual([["retail", "تجزئة وسوبرماركت"]]);
    expect(offeredSectors([])).toEqual([]);
  });
});
