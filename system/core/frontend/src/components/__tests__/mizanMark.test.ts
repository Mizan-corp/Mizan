// The Mizan mark is Mizan's logo: the brand burgundy in every workspace theme, with a lighter set
// for deep surfaces and dark mode. The colours live in tokens.css and styles.css, never in the component, and the
// shell's decorative accents follow the theme tokens. Pinned as a scan, like the palette tests.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const SRC = resolve(__dirname, "../..");
const read = (path: string) => readFileSync(resolve(SRC, path), "utf8");
const HEX = /#[0-9A-Fa-f]{6}\b/g;

describe("the Mizan mark", () => {
  it("carries no colour literal and draws with the mark tokens", () => {
    const logo = read("components/MizanLogo.tsx");
    expect(logo.match(HEX) ?? []).toEqual([]);
    for (const n of [1, 2, 3, 4]) {
      expect(logo).toContain(`var(--mizan-mark-${n})`);
    }
  });

  it("is the brand burgundy, whatever the theme's primary is", () => {
    const css = read("tokens.css") + read("styles.css");
    expect(css).toContain("--mizan-mark-1: #8A293B;");
    expect(css).not.toMatch(/--mizan-mark-\d:[^;]*var\(--primary\)/);
    // Once for light surfaces and once for deep ones.
    for (const n of [1, 2, 3, 4]) {
      expect(css.match(new RegExp(`--mizan-mark-${n}: #`, "g")) ?? []).toHaveLength(2);
    }
  });

  it("no shell decoration hardcodes the old burgundy", () => {
    const retired = /#(651E2C|8A293B|5E1B28|48151F|2E0D14|A63A4E|B86B76)\b/i;
    const offenders = [
      "components/MizanLogo.tsx",
      "components/motion/MizanCursor.tsx",
      "components/motion/MizanReadingProgress.tsx",
      "features/billing/PricingPage.tsx",
    ].filter((path) => retired.test(read(path)));
    expect(offenders).toEqual([]);
  });
});
