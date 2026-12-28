import { describe, expect, it } from "vitest";
import { planMessage } from "./Workspace";
import type { Plan } from "@app/lib/data";

const plan = (id: string, monthly: number | null, annual: number | null) =>
  ({ id, price_monthly_egp: monthly, price_annual_egp: annual }) as Plan;
const w = { name: "محل النور", slug: "alnour" };

describe("the WhatsApp message that asks for a plan", () => {
  it("names the plan, what it costs and the workspace", () => {
    expect(planMessage(w, plan("starter", 449, 4490), "monthly")).toBe(
      "أريد باقة البداية من ميزان، شهر بـ 449 ج.م. مساحة العمل: محل النور (alnour).");
    expect(planMessage(w, plan("pro", 899, 8990), "annual")).toContain("سنة بـ 8,990 ج.م");
  });
  it("gives no price for a plan sold by agreement", () => {
    expect(planMessage(w, plan("enterprise", null, null), "monthly")).toBe(
      "أريد باقة المؤسسات من ميزان. مساحة العمل: محل النور (alnour).");
  });
});
