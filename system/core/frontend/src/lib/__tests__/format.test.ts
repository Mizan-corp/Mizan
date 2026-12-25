import { afterEach, describe, expect, it, vi } from "vitest";
import { D, date, dateTime, formatTime, money, moneyEGP, qty } from "@/lib/format";

describe("decimal-safe money math", () => {
  it("adds without float drift", () => {
    // classic float trap: 0.1 + 0.2 !== 0.3
    expect(D("0.1").plus(D("0.2")).toString()).toBe("0.3");
    expect(D("48.00").plus(D("48.00")).toString()).toBe("96");
  });

  it("computes line totals exactly", () => {
    const line = D("33.10").times(3).minus(D("1.15"));
    expect(line.toString()).toBe("98.15");
  });

  it("handles null/undefined as zero", () => {
    expect(D(null).toString()).toBe("0");
    expect(D(undefined).plus(D("5")).toString()).toBe("5");
  });

  it("formats money with 2 decimals and Arabic locale", () => {
    expect(money("1234.5")).toBe("1,234.50");
    expect(moneyEGP("48")).toContain("48.00");
  });

  it("formats quantities with up to 3 decimals", () => {
    expect(qty("2.5")).toMatch(/2\.5/);
  });
});

// The ERP in English (E1-06b, sf4): dates and money follow the page's language (<html lang>, which
// the ERP sets from its locale). Arabic keeps its words with Latin digits, as before.
describe("dates and money in the page's language", () => {
  const page = (lang: string) => vi.stubGlobal("document", { documentElement: { lang } });
  afterEach(() => vi.unstubAllGlobals());
  const AT = "2026-12-24T10:41:00Z"; // 12:41 in Cairo

  it("writes English in English", () => {
    page("en");
    expect(dateTime(AT)).toBe("24 Dec 2026, 12:41");
    expect(date(AT)).toBe("24 Dec 2026");
    expect(formatTime(AT)).toBe("12:41");
    expect(moneyEGP("1855.5")).toBe("1,855.50 EGP");
  });

  it("keeps Arabic words with Latin digits in Arabic", () => {
    page("ar");
    for (const text of [dateTime(AT), date(AT), moneyEGP("48")]) {
      expect(text).not.toMatch(/[\u0660-\u0669]/);
    }
    expect(date(AT)).toBe("24\u200f/12\u200f/2026");
    expect(dateTime(AT)).toBe("24\u200f/12\u200f/2026، 12:41 م");
    expect(moneyEGP("48")).toBe("48.00 ج.م");
  });

  it("stays Arabic where there is no page", () => {
    expect(moneyEGP("48")).toBe("48.00 ج.م");
  });
});
