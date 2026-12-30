// @vitest-environment jsdom
// What a closed shift says of what was found out after it closed: sales that arrived since, with the difference before them, and
// payments nobody took.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { Corrections, DeletedSales, LateSales, type ShiftSummary } from "../components/ShiftDialogs";

afterEach(cleanup);
const s = (over: Partial<ShiftSummary>) => ({ variance: "0", late_count: 2, late_cash: "200.00", ...over }) as ShiftSummary;
const text = () => document.body.textContent ?? "";

it("says how many, their cash, and what the difference was", () => {
  render(<LateSales s={s({})} counted />);
  expect(text()).toContain("ووصلت بعد إغلاقها: 2، نقديتها 200.00 ج.م");
  expect(screen.getByText(/كان الفرق زيادة 200\.00 ج\.م، وأصبح مطابق/)).toBeTruthy();
  cleanup();
  render(<LateSales s={s({ variance: "-250", late_cash: "200" })} counted />);
  expect(text()).toContain("كان الفرق عجز 50.00 ج.م، وأصبح عجز 250.00 ج.م");
});

it("has no difference to tell of when nobody counted the drawer or no cash came, and nothing without late sales", () => {
  render(<><LateSales s={s({})} counted={false} /><LateSales s={s({ late_cash: "0" })} counted /></>);
  expect(text()).not.toContain("كان الفرق");
  cleanup();
  render(<LateSales s={s({ late_count: 0 })} counted />);
  expect(text()).toBe("");
});

it("tells what is left to settle when that month's pay is closed", () => {
  render(<LateSales s={s({ pay_to_settle: "-200" })} counted />);
  expect(text()).toContain("وعلى الكاشير 200.00 ج.م للتسوية");
});

it("tells of a closing whose sales hadn't arrived: the surplus isn't on the pay, and once it is gone nothing is said", () => {
  render(<LateSales s={s({ late_count: 0, late_cash: "0", variance: "20", pay_to_settle: "20" })} counted />);
  expect(text()).toContain("فلم تُسجَّل الزيادة على مرتب الكاشير: 20.00 ج.م");
  cleanup();
  render(<LateSales s={s({ late_count: 1, late_cash: "20", pay_to_settle: "0" })} counted />);
  expect(text()).toContain("كان الفرق زيادة 20.00 ج.م، وأصبح مطابق");
  expect(text()).not.toContain("مرتب");
});

it("says which part of its shortage was corrected since, by which payment, and when", () => {
  render(<Corrections s={s({ corrections: [{ amount: "100.00", on: "2026-12-29", customer: "محمد علي" }, { amount: "0", on: "2026-12-30", customer: "هدى" }] })} />);
  expect(text().replace(/[\u2066-\u2069]/g, "")).toBe("اتصحّح 100.00 ج.م من العجز ده يوم 29 ديسمبر 2026: دفعة محمد علي ما اتاخدتش.");
  cleanup();
  render(<Corrections s={s({})} />);
  expect(text()).toBe("");
});

it("tells of sales deleted from the device, which are in none of its figures", () => {
  render(<DeletedSales s={s({ deleted_count: 2, deleted_cash: "350.00" })} />);
  expect(text()).toContain("واتحذفت من الجهاز: 2، والجهاز قال إن فيها كاش 350.00 ج.م");
  cleanup();
  render(<DeletedSales s={s({ deleted_count: 0 })} />);
  expect(text()).toBe("");
});
