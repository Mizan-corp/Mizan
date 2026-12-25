// Money on the site's screens is written as the shop writes it (money.format on the server, E1-03):
// exact from the API's decimal text, Latin digits, thousands grouped, the piastres only when there
// are some, and the currency in the screen's language. sf5: the ERP sent 265.0 and screens wrote
// «٢٦٥ ج.م» or rounded; the Wirya orders are 265.00 and 315.00.
import { describe, expect, it } from "vitest";
import { moneyText } from "./money";

describe("moneyText", () => {
  it("writes a whole amount without its piastres, in either language", () => {
    expect(moneyText("265.00", "ar")).toBe("265 ج.م");
    expect(moneyText("265.00", "en")).toBe("265 EGP");
    expect(moneyText("315.00", "en")).toBe("315 EGP");
  });

  it("keeps both digits of the piastres when there are some", () => {
    expect(moneyText("265.50", "ar")).toBe("265.50 ج.م");
    expect(moneyText("265.5", "en")).toBe("265.50 EGP");
    expect(moneyText("0.05", "en")).toBe("0.05 EGP");
  });

  it("groups thousands with Latin digits, exactly", () => {
    expect(moneyText("1855.10", "ar")).toBe("1,855.10 ج.م");
    expect(moneyText("12345678901234.25", "en")).toBe("12,345,678,901,234.25 EGP");
    expect(moneyText("-50.00", "en")).toBe("-50 EGP");
    expect(moneyText("1855.10", "ar")).not.toMatch(/[\u0660-\u0669]/);
  });

  it("reads an older number the same way", () => {
    expect(moneyText(265, "ar")).toBe("265 ج.م");
    expect(moneyText(265.5, "en")).toBe("265.50 EGP");
  });

  it("names another currency by its code in English and its short name in Arabic", () => {
    expect(moneyText("10.00", "en", "SAR")).toBe("10 SAR");
    expect(moneyText("10.00", "ar", "SAR")).toBe("10 ر.س");
    expect(moneyText("10.00", "ar", "XYZ")).toBe("10 XYZ");
  });

  it("writes nothing for no amount, rather than a zero", () => {
    expect(moneyText(null, "ar")).toBe("");
    expect(moneyText(undefined, "en")).toBe("");
    expect(moneyText("", "en")).toBe("");
    expect(moneyText("abc", "en")).toBe("");
  });
});
