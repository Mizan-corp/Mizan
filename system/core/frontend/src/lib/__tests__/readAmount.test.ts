// The one reader of typed amounts: "33,5" was saved as 335 in expenses, salaries and the till (28 Dec 2026).
import { describe, expect, it } from "vitest";
import { readAmount, readSignedAmount } from "../format";

const read = (v: string, places?: number) => readAmount(v, places)?.toString() ?? null;

describe("readAmount", () => {
  it.each([["33.5", "33.5"], ["33,5", "33.5"], ["٣٣٫٥", "33.5"], ["٣٣,٥", "33.5"], ["٣٣٬٥", "33.5"], ["۳۳٫۵", "33.5"], ["33.", "33"], [".5", "0.5"], ["٫٥", "0.5"], ["0", "0"],
    ["1,234", "1234"], ["١٬٢٣٤", "1234"], ["1,234.50", "1234.5"], ["1,234,567.89", "1234567.89"], ["١٬٢٣٤٫٥", "1234.5"], ["1850,50", "1850.5"], ["0,500", "0.5"], ["٠٬٢٥٠", "0.25"], [" 1 250 ", "1250"]])(
    "reads %s as %s", (typed, amount) => expect(read(typed, 2)).toBe(amount));

  it.each(["", " ", "abc", "-5", "1e3", "1,2,3", "12,34,567", "1,8500", "1.850,5", "1.234", ".", "5 ج"])(
    "doesn't guess at %j", (typed) => expect(read(typed, 2)).toBeNull());

  it("takes three decimals for a quantity", () => {
    expect(read("1.234")).toBe("1.234");
    expect(read("1.2345")).toBeNull();
  });
});

it("reads a minus only where it is asked to", () => {
  for (const typed of ["-33,5", "−٣٣٫٥", " -33.5"]) expect(readSignedAmount(typed, 2)?.toString(), typed).toBe("-33.5");
  expect(readSignedAmount("33.5", 2)?.toString()).toBe("33.5");
  expect(readSignedAmount("--5", 2)).toBeNull();
});
