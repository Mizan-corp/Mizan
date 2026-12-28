import { describe, expect, it } from "vitest";
import { dayHeading } from "../format";

describe("dayHeading", () => {
  const now = new Date("2026-12-28T10:00:00Z");
  const at = (iso: string) => dayHeading(iso, now).replace(/[\u2066-\u2069]/g, "");

  it("goes by Cairo's day, not UTC's", () => {
    expect(at("2026-12-27T22:30:00Z")).toBe("النهارده");
    expect(at("2026-12-27T21:30:00Z")).toBe("امبارح");
    expect(at("2026-12-26T21:30:00Z")).toBe("السبت، 26 ديسمبر");
  });
  it("names the year of an older one", () => {
    expect(at("2025-12-28T10:00:00Z")).toBe("الأحد، 28 ديسمبر 2025");
  });
});
