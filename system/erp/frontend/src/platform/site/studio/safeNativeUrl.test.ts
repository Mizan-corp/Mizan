// A link typed with an apostrophe is a link as typed.
//
// safeNativeUrl refused an apostrophe in any address, so "?text=I'd" had to be hand-encoded as
// %27 before the studio would accept it, while the backend's page_url already accepted it: an
// apostrophe is a legal URL character and every href is emitted inside a double-quoted attribute.
// Image addresses stay strict, because an image source can land inside a style value.
import { describe, expect, it } from "vitest";
import { safeNativeUrl } from "./nativeTree";

describe("safeNativeUrl", () => {
  it("accepts an apostrophe in a link, as typed", () => {
    expect(safeNativeUrl("/contact?text=I'd%20like%20a%20quote")).toBe(true);
    expect(safeNativeUrl("https://example.test/search?q=I'd")).toBe(true);
    expect(safeNativeUrl("/product/it's-here")).toBe(true);
  });

  it("still refuses an apostrophe in an image address", () => {
    expect(safeNativeUrl("/uploads/it's.png", true)).toBe(false);
  });

  it("still refuses what could break markup or smuggle a protocol", () => {
    for (const bad of ['/x"onmouseover=alert(1)', "/x<script>", "//evil.test/x", "/x\\y", "javascript:alert(1)", "/x\ny"]) {
      expect(safeNativeUrl(bad)).toBe(false);
    }
  });
});
