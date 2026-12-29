import { describe, expect, it } from "vitest";
import { callableNumber } from "./phone";

const EGYPT = { cc: "20", trunk: "0", length: 10, starts: ["10", "11", "12", "15"], wrong: { ar: "", en: "" } };
const of = (typed: string) => { const n = callableNumber(typed, EGYPT); return n && [n.number, n.landline]; };

// The same cases as the server's test_repairs_phone.py.
describe("a phone the team types", () => {
  it("is kept in one shape", () => {
    for (const typed of ["01012345678", "٠١٠ ١٢٣٤ ٥٦٧٨", "+20 101 234 5678", "1012345678", " 010-1234-5678 "]) expect(of(typed), typed).toEqual(["01012345678", false]);
    expect(of("(02) 2735-1234")).toEqual(["0227351234", true]);
    expect(of("27351234")).toEqual(["27351234", true]);
    expect(of("+20 2 27351234")).toEqual(["+20227351234", true]);
    for (const typed of ["+49 151 12345678", "0049 151 12345678"]) expect(of(typed), typed).toEqual(["+4915112345678", false]);
  });
  it("is doubted when it starts like a mobile and isn't one, and kept all the same", () => {
    for (const typed of ["0190000003", "190000003", "+20 19 0000 0003", "0133251234"]) expect(callableNumber(typed, EGYPT), typed).toMatchObject({ landline: true, odd: true });
    for (const typed of ["0227351234", "27351234", "+20 2 27351234", "+49 151 12345678", "01012345678"]) expect(callableNumber(typed, EGYPT)?.odd, typed).toBeFalsy();
  });
  it("is refused when nobody could call it", () => {
    for (const typed of ["abc", "01012345678 abc", "", "12345", "0101234567", "010123456789", "+20101234567", "+1234", "1".repeat(16)]) expect(of(typed), typed).toBeNull();
  });
});
