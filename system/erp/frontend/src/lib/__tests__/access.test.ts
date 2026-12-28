import { describe, expect, it } from "vitest";
import { type Access, daysUntil, endedNow } from "../access";

const at = (iso: string) => Date.parse(iso);
const access = (extra: Partial<Access> = {}): Access =>
  ({ trial: false, ends_at: "2026-12-31T10:00:00Z", ended: null, pays: false, ...extra });

describe("the days until the plan ends", () => {
  it("counts days on Cairo's calendar, not 24-hour periods", () => {
    expect(daysUntil("2026-12-31T10:00:00Z", at("2026-12-28T20:00:00Z"))).toBe(3); // 62 hours
    expect(daysUntil("2026-12-31T10:00:00Z", at("2026-12-30T22:30:00Z"))).toBe(0); // 00:30 on the 31st in Cairo
    expect(daysUntil("2026-12-31T22:30:00Z", at("2026-12-31T09:00:00Z"))).toBe(1); // already 1 January in Cairo
  });
});

describe("whether it has ended", () => {
  const after = at("2026-12-31T10:00:01Z");
  it("is the server's word while it answers, whatever this device's clock says", () => {
    expect(endedNow(access(), true, after)).toBeNull();
    expect(endedNow(access({ ended: "paid" }), true, at("2026-12-01T00:00:00Z"))).toBe("paid");
  });
  it("without a connection, comes from the end date the server gave", () => {
    expect(endedNow(access(), false, at("2026-12-31T09:59:00Z"))).toBeNull();
    expect(endedNow(access(), false, after)).toBe("paid");
    expect(endedNow(access({ trial: true }), false, after)).toBe("trial");
    expect(endedNow(access({ ends_at: null }), false, after)).toBeNull();
  });
});
