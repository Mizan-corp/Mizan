import { describe, expect, it } from "vitest";
import { businessName } from "../businessName";

describe("businessName", () => {
  it("reads the name in the page's own language", () => {
    const names = { company_name_ar: "ويريا", company_name_en: "Wirya" };
    expect(businessName(names, "wirya-rebuild-test", true)).toBe("ويريا");
    expect(businessName(names, "wirya-rebuild-test", false)).toBe("Wirya");
  });

  it("falls back to the other language before the single field or the tenant record", () => {
    // A business that has only written its name in Arabic must still show that
    // name on its English page, not the tenant record name.
    expect(businessName({ company_name_ar: "ويريا", company_name: "legacy" }, "tenant-record", false)).toBe("ويريا");
    expect(businessName({ company_name_en: "Wirya", company_name: "legacy" }, "tenant-record", true)).toBe("Wirya");
  });

  it("shows the Arabic name given at sign-up on an Arabic page, once an English one is added", () => {
    expect(businessName({ company_name_en: "Signup Test", company_name: "تجربة تسجيل" }, "rec", true)).toBe("تجربة تسجيل");
    expect(businessName({ company_name_en: "Signup Test" }, "تجربة تسجيل", true)).toBe("تجربة تسجيل");
    expect(businessName({ company_name_en: "Signup Test" }, "تجربة تسجيل", false)).toBe("Signup Test");
  });

  it("keeps the single field as the fallback for workspaces that never set two", () => {
    expect(businessName({ company_name: "ويريا" }, "tenant-record", true)).toBe("ويريا");
    expect(businessName({ company_name: "ويريا" }, "tenant-record", false)).toBe("ويريا");
  });

  it("uses the tenant record only when no business name is set at all", () => {
    expect(businessName({}, "wirya-rebuild-test", false)).toBe("wirya-rebuild-test");
    expect(businessName(null, "wirya-rebuild-test", true)).toBe("wirya-rebuild-test");
    expect(businessName({ company_name_ar: "   ", company_name_en: "  " }, "rec", true)).toBe("rec");
  });

  it("is empty rather than undefined when nothing is known", () => {
    expect(businessName(undefined, undefined, true)).toBe("");
  });
});
