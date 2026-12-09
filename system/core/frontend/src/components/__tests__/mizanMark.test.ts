// The Mizan mark and the shell's decorative accents belong to the palette, not to a
// hardcoded burgundy. A literal here is a colour the palette switch cannot reach: the
// product stays burgundy inside a teal identity. Pinned as a scan, like the palette tests.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const SRC = resolve(__dirname, "../..");
const read = (path: string) => readFileSync(resolve(SRC, path), "utf8");
const HEX = /#[0-9A-Fa-f]{6}\b/g;

describe("the Mizan mark takes its colour from the palette", () => {
  it("the logo carries no colour literal and draws with the mark tokens", () => {
    const logo = read("components/MizanLogo.tsx");
    expect(logo.match(HEX) ?? []).toEqual([]);
    for (const n of [1, 2, 3, 4]) {
      expect(logo).toContain(`var(--mizan-mark-${n})`);
    }
  });

  it("the mark tokens are declared once, in the palette block", () => {
    const css = read("styles.css");
    for (const n of [1, 2, 3, 4]) {
      expect(css.match(new RegExp(`--mizan-mark-${n}:`, "g")) ?? []).toHaveLength(1);
    }
    // Derived from the palette primary, so one value flips the whole mark.
    expect(css).toContain("--mizan-mark-1: color-mix(in srgb, var(--primary)");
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
