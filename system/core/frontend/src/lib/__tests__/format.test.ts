import { afterEach, describe, expect, it, vi } from "vitest";
import { D, date, dateTime, dayMonth, formatTime, longDate, money, moneyEGP, nearDateTime, qty, signedMoney } from "@/lib/format";

/** A date without the marks that keep it whole. */
const bare = (text: string) => text.replace(/[\u2066-\u2069]/g, "");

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
    expect(bare(dateTime(AT))).toBe("24 Dec 2026, 12:41 PM");
    expect(bare(date(AT))).toBe("24 Dec 2026");
    expect(bare(formatTime(AT))).toBe("12:41 PM");
    expect(bare(dayMonth(AT))).toBe("24 December");
    expect(bare(longDate(AT))).toBe("Thursday, 24 December 2026");
    expect(moneyEGP("1855.5")).toBe("1,855.50 EGP");
  });

  it("writes Arabic with the month's name, never 24/12/2026 (the tester, 28 Dec)", () => {
    page("ar");
    expect(bare(dateTime(AT))).toBe("24 ديسمبر 2026، 12:41 م");
    expect(bare(dateTime("2026-12-28T01:00:00Z"))).toBe("28 ديسمبر 2026، 3:00 ص");
    expect(bare(date(AT))).toBe("24 ديسمبر 2026");
    expect(bare(formatTime(AT))).toBe("12:41 م");
    expect(bare(dayMonth(AT))).toBe("24 ديسمبر");
    expect(bare(longDate(AT))).toBe("الخميس، 24 ديسمبر 2026");
  });

  it("says the year of a near moment only when it isn't this one", () => {
    const near = (lang: string, now: string) => { page(lang); return bare(nearDateTime(AT, new Date(now))); };
    expect(near("ar", "2026-12-30T00:00:00Z")).toBe("24 ديسمبر، 12:41 م");
    expect(near("ar", "2026-12-31T22:30:00Z"), "2027 already in Cairo").toBe("24 ديسمبر 2026، 12:41 م");
    expect(near("en", "2026-12-30T00:00:00Z")).toBe("24 Dec, 12:41 PM");
    expect(near("en", "2027-01-02T00:00:00Z")).toBe("24 Dec 2026, 12:41 PM");
    expect(nearDateTime(null)).toBe("—");
  });

  // A number cell is left to right (`.num`). «‏28‏/12‏/2026، 3:00 ص» fell apart in one: the day landed at
  // the far end, «/2026/12، 3:00 ص28». Each date carries its own direction, whatever is around it.
  it.each([["ar", "\u2067"], ["en", "\u2066"]])("holds together in a cell of the other direction (%s)", (lang, opens) => {
    page(lang);
    for (const text of [dateTime(AT), date(AT), formatTime(AT), dayMonth(AT), longDate(AT)]) {
      expect(text.startsWith(opens) && text.endsWith("\u2069")).toBe(true);
      expect(bare(text)).not.toMatch(/[\u200e\u200f\u202f\u00a0/]/);
    }
  });

  it("says nothing for no date, and for one that isn't a date", () => {
    for (const v of [null, undefined, "", "not a date"]) for (const f of [dateTime, date, formatTime, dayMonth, longDate]) expect(f(v)).toBe("—");
  });

  it("keeps Arabic words with Latin digits in Arabic", () => {
    page("ar");
    for (const text of [dateTime(AT), date(AT), moneyEGP("48")]) {
      expect(text).not.toMatch(/[\u0660-\u0669]/);
    }
    expect(moneyEGP("48")).toBe("48.00 ج.م");
  });

  it("keeps a sign with its number, whatever is written after it", () => {
    expect(money("-350")).toBe("\u2066-350.00\u2069");
    expect(moneyEGP("-350.5")).toBe("\u2066-350.50\u2069 ج.م");
  });

  it("writes what comes in and goes out with its sign on the number's left", () => {
    expect(signedMoney("+", "1850")).toBe("\u2066+1,850.00\u2069");
    expect(signedMoney("−", 350.5)).toBe("\u2066−350.50\u2069");
    expect(signedMoney("+", "-20")).toBe("\u2066−20.00\u2069");
  });

  it("stays Arabic where there is no page", () => {
    expect(moneyEGP("48")).toBe("48.00 ج.م");
  });
});
