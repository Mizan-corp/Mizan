import { describe, expect, it } from "vitest";
import { type PeriodInvoice, planSpans } from "../planTime";

const NOW = Date.parse("2026-12-28T10:00:00Z");
const day = (n: number) => new Date(NOW + n * 86_400_000).toISOString();
const inv = (plan: string, from: number, to: number, over: Partial<PeriodInvoice> = {}): PeriodInvoice => ({
  plan, status: "paid", method: "instapay", period_start: day(from), period_end: day(to), ...over,
});
const free = { method: "complimentary" };

describe("planSpans", () => {
  it("joins a renewal to the period it follows", () => {
    expect(planSpans([inv("pro", 20, 50), inv("pro", -10, 20)], NOW)).toEqual([{ plan: "pro", free: false, until: day(50) }]);
  });
  it("gives the paid plan back when a free bigger one ends", () => {
    expect(planSpans([inv("starter", -5, 85), inv("pro", -1, 14, free)], NOW)).toEqual([
      { plan: "pro", free: true, until: day(14) },
      { plan: "starter", free: false, until: day(85) },
    ]);
  });
  it("starts a smaller plan paid ahead when the current one ends", () => {
    expect(planSpans([inv("pro", -5, 25), inv("starter", 25, 55)], NOW)).toEqual([
      { plan: "pro", free: false, until: day(25) },
      { plan: "starter", free: false, until: day(55) },
    ]);
  });
  it("counts only what is paid and still running", () => {
    expect(planSpans([
      inv("pro", -5, 25, { status: "void" }), inv("pro", -5, 25, { status: "pending" }), inv("starter", -40, -10),
      inv("starter", -3, -3), inv("starter", -1, 0, { period_end: null }),
    ], NOW)).toEqual([]);
  });
});
