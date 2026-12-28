import { describe, expect, it } from "vitest";
import { moneyIssue, readAs, readMoney, UNREAD } from "../money";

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
