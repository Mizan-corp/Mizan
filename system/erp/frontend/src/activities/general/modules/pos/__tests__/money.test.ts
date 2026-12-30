import { describe, expect, it } from "vitest";
import { amountTyped, moneyIssue, readAs, readMoney, UNREAD } from "../money";

describe("money typed at the till", () => {
  it.each([
    ["33,5", "33.5"], ["٣٣٫٥", "33.5"], ["٣٣,٥", "33.5"], ["33.5", "33.5"], [" 100 ", "100"], ["1,234.50", "1234.5"], ["۱۲", "12"],
    ["33.", "33"], ["33,", "33"], [".5", "0.5"], ["٫٥", "0.5"], ["0", "0"],
    ["0,500", "0.5"], ["٠٬٥٠٠", "0.5"], ["٣٣٬٥", "33.5"], ["1,250", "1250"], ["١٬٢٥٠٫٥", "1250.5"],
  ])("«%s» is %s", (text, read) => {
    expect(readAs(text)).toBe(read);
    expect(readMoney(text).unread).toBe(false);
  });

  it.each(["abc", "33x", "-5", "33.505", "1.2.3", "12 ج.م", "."])("«%s» isn't an amount, and no part of it is taken for one", (text) => {
    expect(readMoney(text)).toEqual({ amount: null, unread: true });
    expect(readAs(text)).toBe("");
    expect(moneyIssue(text, "اكتبه")).toEqual({ text: UNREAD, now: true });
  });

  it("an empty box is missing only where it is needed, and only once asked", () => {
    expect(readMoney("  ")).toEqual({ amount: null, unread: false });
    expect(moneyIssue("")).toBeNull();
    expect(moneyIssue("", "اكتبه")).toEqual({ text: "اكتبه" });
    expect(moneyIssue("0", "اكتبه")).toBeNull();
    expect(moneyIssue("0", "أكبر من صفر", true)).toEqual({ text: "أكبر من صفر" });
  });
});

describe("amountTyped", () => {
  it("reads an amount as it is typed: 33,5 is 33.5 and 1,500 is 1500, in Arabic digits too", () => {
    const read = { "": "", "300": "300", "33,5": "33.5", "33.5": "33.5", "33,": "33", "1,500": "1500", "1,500.25": "1500.25", "٣٣٫٥": "33.5", "٣٣,٥": "33.5",
      "١٬٥٠٠": "1500", ".5": "0.5", ",": "0", "12.50": "12.5", "1 500": "1500" };
    for (const [typed, value] of Object.entries(read)) expect([typed, amountTyped(typed)?.value]).toEqual([typed, value]);
  });
  it("the box keeps it as it was typed", () => {
    expect(amountTyped("1,500")?.text).toBe("1,500");
    expect(amountTyped("٣٣٫٥")?.text).toBe("33.5");
  });
  it("a key that makes no amount does nothing: a third decimal, a letter, a second point", () => {
    for (const typed of ["33.555", "3a", "1.2.3", "-5", "1,5000"]) expect(amountTyped(typed)).toBeNull();
  });
});
