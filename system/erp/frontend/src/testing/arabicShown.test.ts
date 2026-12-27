// @vitest-environment jsdom
// The helper the English-mode tests rely on (E1-06b). `@/i18n` puts lang="ar" on <html> when it loads;
// the helper took that for a mark on every text, so an English test could pass over an Arabic screen.
import { afterEach, describe, expect, it } from "vitest";
import { arabicShown } from "./arabicShown";

afterEach(() => {
  document.body.innerHTML = "";
  document.documentElement.removeAttribute("lang");
});

describe("arabicShown", () => {
  it.each(["ar", "en"])("lists a screen's Arabic whatever the page's own language (<html lang=%s>)", (lang) => {
    document.documentElement.lang = lang;
    document.body.innerHTML = '<p>الأصناف</p><button aria-label="حذف">x</button><p>Products</p>';
    expect(arabicShown()).toEqual(["الأصناف", "[aria-label] حذف"]);
  });

  it("passes what the screen marks as the owner's Arabic, and names it is told are data", () => {
    document.documentElement.lang = "ar";
    document.body.innerHTML = '<p lang="ar">بن محوج</p><button aria-label="Select بن محوج">x</button>';
    expect(arabicShown(document.body, ["بن محوج"])).toEqual([]);
    expect(arabicShown()).toEqual(["[aria-label] Select بن محوج"]);
  });
});
