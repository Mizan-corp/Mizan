// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useI18nStore } from "@/i18n";

vi.mock("@/lib/api", async (original) => ({ ...(await original<object>()), api: { get: () => Promise.resolve({ currency: "EGP" }) } }));

import DayPay from "./DayPay";

const nothing = () => undefined;
const show = (days: string | number | null) => render(
  <QueryClientProvider client={new QueryClient()}><DayPay values={{ "hr.days_in_month": days }} set={nothing} problems={{}} path="" onDirty={nothing} onWork={nothing} about={nothing} aboutHelp={nothing} /></QueryClientProvider>,
);
afterEach(() => { cleanup(); useI18nStore.setState({ locale: "ar" }); });

it("works out a day's pay by the days as they are typed, and says nothing of what it can't read", () => {
  show("٣٠");
  expect(screen.getByText("200.00 ج.م")).toBeTruthy();
  for (const wrong of ["", "0", "26.5", "كام", "40"]) {
    cleanup();
    expect(show(wrong).container.textContent, wrong).toBe("");
  }
  useI18nStore.setState({ locale: "en" });
  show(26);
  expect(document.body.textContent).toBe("6,000.00 EGP salary ÷ 26 days = 230.77 EGP a day");
});
