// @vitest-environment jsdom
// What a closed shift says of the sales that arrived after it closed: how many, and the difference before them.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";

import { LateSales, type ShiftSummary } from "../components/ShiftDialogs";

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

it("tells of a closing whose sales hadn't arrived: the difference isn't on the pay, and once it is gone there is nothing to settle", () => {
  render(<LateSales s={s({ late_count: 0, late_cash: "0", variance: "20", pay_to_settle: "20", pay_held: true })} counted />);
  expect(text()).toContain("فلم يُسجَّل الفرق على مرتب الكاشير: زيادة 20.00 ج.م للتسوية");
  cleanup();
  render(<LateSales s={s({ late_count: 1, late_cash: "20", pay_to_settle: "0", pay_held: true })} counted />);
  expect(text()).toContain("كان الفرق زيادة 20.00 ج.م، وأصبح مطابق");
  expect(text()).not.toContain("للتسوية");
});
