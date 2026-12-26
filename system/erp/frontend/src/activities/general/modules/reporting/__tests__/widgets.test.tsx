// @vitest-environment jsdom
// The home's revenue card compares today with yesterday (sf10). A full return made today -265 against
// yesterday's 265, and the card said «200.0% عن أمس», with no sign. The change now carries its sign
// and direction ("-200%", down). With nothing to compare against (yesterday nothing, or below zero)
// it says «مفيش مقارنة» / "No comparison" rather than a misleading percent.
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { changeFromYesterday, changeText } from "../lib";

const state = vi.hoisted(() => ({
  locale: "ar" as "ar" | "en",
  today: "0",
  yesterday: "0",
}));

vi.mock("../api", () => ({
  useDailySales: () => ({ data: { total_sales: state.today, invoice_count: 1 }, isLoading: false, isError: false }),
  useMonthlySales: () => ({ data: { total_sales: "0", invoice_count: 0 }, isLoading: false, isError: false }),
  useSalesTrend: () => ({ data: [{ total_sales: state.yesterday }, { total_sales: state.today }], isLoading: false, isError: false }),
}));
vi.mock("@/i18n", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/i18n")>()),
  useI18nStore: (sel: (s: { locale: string }) => unknown) => sel({ locale: state.locale }),
}));

import { SalesToday } from "../widgets";

afterEach(cleanup);

/** The card's comparison with yesterday: its words and its direction. */
function change(locale: "ar" | "en", today: string, yesterday: string) {
  Object.assign(state, { locale, today, yesterday });
  render(<SalesToday />);
  const badge = document.querySelector<HTMLElement>("[data-change]")!;
  return { text: badge.textContent, direction: badge.dataset.change, badge };
}

describe("changeFromYesterday", () => {
  it("gives the change in percent with its sign", () => {
    expect(changeFromYesterday(-265, 265)).toBe(-200);
    expect(changeFromYesterday(300, 200)).toBe(50);
    expect(changeFromYesterday(200, 200)).toBe(0);
  });

  it("has nothing to compare with when yesterday was nothing or below zero", () => {
    expect(changeFromYesterday(265, 0)).toBeNull();
    expect(changeFromYesterday(0, 0)).toBeNull();
    expect(changeFromYesterday(100, -50)).toBeNull();
  });

  it("writes the change with its sign and no needless decimals", () => {
    expect(changeText(-200)).toBe("-200%");
    expect(changeText(50)).toBe("+50%");
    expect(changeText(12.345)).toBe("+12.3%");
    expect(changeText(0)).toBe("0%");
  });
});

describe("the revenue card", () => {
  it.each([
    ["ar", "-200% عن أمس"],
    ["en", "-200% vs yesterday"],
  ] as const)("shows a fall below zero as one, down (%s)", (locale, said) => {
    const { text, direction, badge } = change(locale, "-265", "265");
    expect([text, direction]).toEqual([said, "down"]);
    expect(badge.querySelector(".lucide-arrow-down-right")).toBeTruthy();
    expect(document.querySelector(".lucide-arrow-up-right")).toBeNull();
    // The sign stays on the number's left in the Arabic card too.
    expect(badge.querySelector("bdi")?.getAttribute("dir")).toBe("ltr");
  });

  it.each([
    ["ar", "+50% عن أمس"],
    ["en", "+50% vs yesterday"],
  ] as const)("shows a rise as one, up (%s)", (locale, said) => {
    const { text, direction, badge } = change(locale, "300", "200");
    expect([text, direction]).toEqual([said, "up"]);
    expect(badge.querySelector(".lucide-arrow-up-right")).toBeTruthy();
  });

  it.each([
    ["ar", "265", "0", "مفيش مقارنة"],
    ["en", "265", "0", "No comparison"],
    ["ar", "100", "-50", "مفيش مقارنة"],
    ["en", "-265", "-30", "No comparison"],
  ] as const)("says there is no comparison rather than a percent (%s, today %s, yesterday %s)", (locale, today, yesterday, said) => {
    const { text, direction } = change(locale, today, yesterday);
    expect([text, direction]).toEqual([said, "none"]);
    expect(document.body.textContent).not.toMatch(/%/);
    expect(document.querySelector(".lucide-arrow-up-right, .lucide-arrow-down-right")).toBeNull();
  });
});
