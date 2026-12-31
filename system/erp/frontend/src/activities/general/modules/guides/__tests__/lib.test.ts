import { describe, expect, it } from "vitest";
import { dirOf, EMPTY, linkOf, listed, missing, photoProblem, same, when } from "../lib";
import type { GuideRecord } from "../api";

const record: GuideRecord = { source: "helpdesk.services", id: "s1", kind: "service", name: "تنظيف", name_en: "", price: null, price_en: null, photo: null, on_site: true };

describe("what a guide needs before it goes on the website", () => {
  it("is a title, a text with words in it, and a service or product when the shop has any", () => {
    expect(missing(EMPTY, "ar", true)).toEqual(["title", "body", "record"]);
    expect(missing({ ...EMPTY, title: "  ", body: "<p>&nbsp;<br></p>" }, "ar", false)).toEqual(["title", "body"]);
    expect(missing({ ...EMPTY, title: "ليه؟", body: "<p>عشان</p>", record }, "ar", true)).toEqual([]);
  });

  it("asks for the website's main language, not the other one", () => {
    const arabic = { ...EMPTY, title: "ليه؟", body: "<p>عشان</p>", record };
    expect(missing(arabic, "en", true)).toEqual(["title", "body"]);
  });

  it("lists it in either language", () => {
    expect(listed(["العنوان", "الكلام", "الخدمة أو المنتج"], false)).toBe("العنوان، والكلام، والخدمة أو المنتج");
    expect(listed(["a title", "the text", "a service or product"], true)).toBe("a title, the text and a service or product");
    expect(listed(["العنوان"], false)).toBe("العنوان");
  });
});

it("counts a change of what the guide leads to, not of that record's own name or price", () => {
  const form = { ...EMPTY, record };
  expect(same(form, { ...form, record: { ...record, name: "تنظيف داخلي", price: "350 ج.م" } })).toBe(true);
  expect(same(form, { ...form, record: { ...record, id: "s2" } })).toBe(false);
  expect(same(form, { ...form, record: null })).toBe(false);
});

it("writes the day a guide changed: today and yesterday by name, another year with its year", () => {
  const now = new Date("2026-12-29T10:00:00Z");
  expect(when("2026-12-29T08:00:00Z", now)).toBe("النهارده");
  expect(when("2026-12-28T08:00:00Z", now)).toBe("امبارح");
  expect(when("2026-12-20T08:00:00Z", now).replace(/[\u2066-\u2069]/g, "")).toBe("20 ديسمبر");
  expect(when("2025-12-20T08:00:00Z", now)).toContain("2025");
});

it("makes a link of what was typed, and never of a script", () => {
  expect(linkOf(" allmizan.live/help ")).toBe("https://allmizan.live/help");
  expect(linkOf("http://example.com")).toBe("http://example.com");
  expect(linkOf("tel:01000000000")).toBe("tel:01000000000");
  for (const bad of ["", "كلام عادي", "javascript:alert(1)", "example"]) expect(linkOf(bad)).toBeNull();
});

it("says why a file can't be the photo", () => {
  const file = (type: string, size: number) => Object.defineProperty(new File(["x"], "x", { type }), "size", { value: size });
  expect(photoProblem(file("image/webp", 1000))).toBeNull();
  expect(photoProblem(file("application/pdf", 1000))).toBe("الصورة لازم تكون JPG أو PNG أو WebP");
  expect(photoProblem(file("image/png", 6 * 1024 * 1024))).toBe("الصورة أكبر من 5 ميجا");
});

it("reads a name the way its language does, whatever word it begins with", () => {
  expect([dirOf("SSD ولا هارد عادي؟"), dirOf("هارد SSD"), dirOf("Why is it hot?")]).toEqual(["rtl", "rtl", "ltr"]);
});
