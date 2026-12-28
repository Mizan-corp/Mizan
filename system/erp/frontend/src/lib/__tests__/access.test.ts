import { describe, expect, it } from "vitest";
import { type Access, endedNow, noticeDue } from "../access";

const at = (iso: string) => Date.parse(iso);
const access = (extra: Partial<Access> = {}): Access =>
  ({ trial: false, ends_at: "2026-12-31T10:00:00Z", ended: null, pays: false, ...extra });

describe("the notice before the end", () => {
  it("is up in the server's last 7 days, for who pays", () => {
    expect([8, 7, 1].map((days_left) => noticeDue(access({ pays: true, days_left })))).toEqual([false, true, true]);
    expect(noticeDue(access({ days_left: 1 }))).toBe(false);
    expect(noticeDue(access({ pays: true }))).toBe(false); // an answer remembered from before the count was in it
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
