import { describe, expect, it } from "vitest";
import { typedAmount } from "./ticketView";

describe("typedAmount", () => {
  it("reads an amount as people type it, and never rounds one", () => {
    for (const [typed, amount] of [["1850", "1850"], [" 1,850.5 ", "1850.5"], ["١٨٥٠", "1850"], ["١٬٨٥٠٫٥٠", "1850.50"], ["۲۵۰", "250"]]) {
      expect(typedAmount(typed), typed).toBe(amount);
    }
    for (const typed of ["", "0", "0.00", "-5", "10.555", "abc", "12345678901", "1.2.3"]) expect(typedAmount(typed), typed).toBeNull();
  });
});
