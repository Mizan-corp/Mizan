import { describe, expect, it } from "vitest";
import { ANNUAL_MONTHS, COMPARISON, INVOICE_LIMIT, PLANS, TRIAL_DAYS, TRIAL_SUMMARY, isUnlimited, limitText } from "../plans";

const fmt = (n: number) => n.toLocaleString("en-US");

describe("the plans file (app/catalog/plans.json)", () => {
  it("keeps the owner's prices, and a year costs ten months", () => {
    expect(PLANS.map((p) => [p.id, p.price_egp])).toEqual([
      ["trial", 0],
      ["starter", 450],
      ["pro", 850],
      ["enterprise", 1950],
    ]);
    expect(ANNUAL_MONTHS).toBe(10);
    for (const p of PLANS) expect(p.price_annual_egp).toBe(p.price_egp * 10);
    expect(TRIAL_DAYS).toBe(14);
  });

  it("says each plan's limits in its features, in Arabic and English", () => {
    for (const p of PLANS) {
      expect(p.features.length, p.id).toBe(p.en.features.length);
      const ar = p.features.join(" | ");
      const en = p.en.features.join(" | ");
      const { max_users, max_branches, max_monthly_sales, max_storage_mb } = p.limits;
      expect(ar, p.id).toContain(`${max_storage_mb / 1024} جيجابايت`);
      expect(en, p.id).toContain(`${max_storage_mb / 1024} GB`);
      if (isUnlimited("max_monthly_sales", max_monthly_sales)) {
        expect(ar).toContain("فواتير بيع بلا حدود");
        expect(en).toContain("Unlimited sales invoices");
      } else {
        expect(ar, p.id).toContain(`${fmt(max_monthly_sales)} فاتورة بيع شهريًا`);
        expect(en, p.id).toContain(`${fmt(max_monthly_sales)} sales invoices a month`);
      }
      if (isUnlimited("max_users", max_users)) expect(en).toContain("Unlimited branches and users");
      else expect(en, p.id).toContain(`Up to ${max_users} users`);
      if (!isUnlimited("max_branches", max_branches)) expect(en, p.id).toMatch(new RegExp(`\\b${max_branches} branch`));
    }
  });

  it("states the trial's real limits", () => {
    const trial = PLANS.find((p) => p.id === "trial")!;
    expect(TRIAL_SUMMARY.en).toContain(`${TRIAL_DAYS} days`);
    expect(TRIAL_SUMMARY.en).toContain(`up to ${trial.limits.max_users} users`);
    expect(TRIAL_SUMMARY.en).toContain(`${trial.limits.max_monthly_sales} sales invoices a month`);
    expect(TRIAL_SUMMARY.en).toContain(`${trial.limits.max_storage_mb / 1024} GB`);
    expect(TRIAL_SUMMARY.ar).toContain(`${TRIAL_DAYS} يومًا`);
    expect(TRIAL_SUMMARY.ar).toContain(`${trial.limits.max_monthly_sales} فاتورة بيع`);
  });

  it("never promises unlimited storage or plan-limited activities", () => {
    const copy = JSON.stringify(PLANS) + JSON.stringify(COMPARISON);
    expect(copy).not.toMatch(/تخزين[^"]*غير محدود|غير محدود[^"]*تخزين|[Uu]nlimited (cloud )?storage/);
    expect(copy).not.toMatch(/الأنشطة الـ ?30|All 30|Phase|كوليكشنات/);
    for (const p of PLANS) expect(limitText("max_storage_mb", p.limits.max_storage_mb, "en")).not.toBe("Unlimited");
  });

  it("explains what the invoice limit counts", () => {
    for (const word of ["Quotations", "drafts", "returns", "cancelled"]) expect(INVOICE_LIMIT.rule.en).toContain(word);
    for (const word of ["عروض الأسعار", "المسودات", "المرتجعات", "الملغاة"]) expect(INVOICE_LIMIT.rule.ar).toContain(word);
  });
});
