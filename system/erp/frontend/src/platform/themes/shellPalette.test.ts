/**
 * The admin shell's palette is the Wirya identity (light sidebar, teal primary), approved as a
 * mockup before it was built. These checks keep the three copies of it honest:
 *   - app/themes/_palettes/wirya.json      the palette a workspace actually receives;
 *   - system/core/frontend/src/styles.css  the fallback used before a theme pack loads;
 *   - components/kit/button.tsx            hover must use the token, not an opacity trick.
 * They also keep the old burgundy literals from creeping back in.
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { themeCss, type ThemePack } from "@/lib/theme";

const here = (rel: string) => fileURLToPath(new URL(rel, import.meta.url));
const CSS = readFileSync(here("../../../../../core/frontend/src/styles.css"), "utf8");
const PALETTE = JSON.parse(readFileSync(here("../../../../../core/backend/app/themes/_palettes/wirya.json"), "utf8")) as {
  id: string;
  colors: { light: Record<string, string>; dark: Record<string, string> };
};
const BUTTON = readFileSync(here("../../../../../core/frontend/src/components/kit/button.tsx"), "utf8");

/** The declarations of one `selector { ... }` block, keyed by custom property name. */
function block(css: string, selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  expect(start, `missing ${selector}`).toBeGreaterThan(-1);
  const open = css.indexOf("{", start);
  const close = css.indexOf("}", open);
  const out: Record<string, string> = {};
  for (const line of css.slice(open + 1, close).split("\n")) {
    const m = /^\s*(--[a-z0-9-]+):\s*([^;]+);/.exec(line);
    if (m) out[m[1]] = m[2].trim();
  }
  return out;
}

const BURGUNDY = ["#651e2c", "#35151d", "#481822", "#521723", "#b86b76", "#d4626e", "#faf6f0",
  "#f5ebdd", "#e7d6c1", "#efe4d6", "#262321", "#77716e", "#decfc0"];

describe("admin shell palette", () => {
  it("no burgundy literal survives in the stylesheet", () => {
    const lower = CSS.toLowerCase();
    for (const hex of BURGUNDY) expect(lower.includes(hex), `${hex} still hardcoded`).toBe(false);
  });

  it("the default theme block is the shipped palette, token for token", () => {
    const light = block(CSS, '[data-theme="mizan"] {');
    for (const [token, value] of Object.entries(PALETTE.colors.light)) {
      expect(light[`--${token}`], `--${token}`).toBe(value);
    }
    const dark = block(CSS, 'html.dark[data-theme="mizan"] {');
    for (const [token, value] of Object.entries(PALETTE.colors.dark)) {
      expect(dark[`--${token}`], `dark --${token}`).toBe(value);
    }
  });

  it("a palette becomes CSS variables, hover included", () => {
    const theme: ThemePack = { id: PALETTE.id, name: "x", colors: PALETTE.colors };
    const css = themeCss(theme, "/api");
    expect(css).toContain("--primary-hover: #33BDF0;");
    expect(css).toContain("--brand-deep: #00171F;");
    expect(css).toContain("--sidebar: #FFFFFF;");
    expect(css).toContain("--primary: #00A8E8;");
  });

  it("the default theme asks for the Arabic face the mockup used", () => {
    const theme = JSON.parse(readFileSync(here("../../../../../core/backend/app/themes/mizan/theme.json"), "utf8")) as ThemePack;
    const css = themeCss(theme, "/api");
    expect(css).toContain('--font-sans: "Manrope", "IBM Plex Sans Arabic"');
  });

  it("primary buttons hover through the token, not a faded primary", () => {
    expect(BUTTON).toContain("hover:bg-primary-hover");
    expect(BUTTON).not.toMatch(/hover:bg-primary\/\d/);
  });
});
