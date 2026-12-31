/**
 * Mizan's own screens wear Mizan's own identity: Oxblood Burgundy #651E2C on Warm Ivory. On
 * 9 December 2026 one shop's palette became the default theme and turned the owner panel, the
 * admin panel, the ERP and every sign-in page into that shop's blue. These checks pin the brand,
 * and keep its copies honest:
 *   - app/themes/_palettes/mizan.json      the palette a workspace actually receives;
 *   - system/core/frontend/src/tokens.css  the fallback used before a theme pack loads;
 *   - components/kit/button.tsx            hover must use the token, not an opacity trick.
 */
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { themeCss, type ThemePack } from "@/lib/theme";

const here = (rel: string) => fileURLToPath(new URL(rel, import.meta.url));
const CSS = ["tokens.css", "styles.css"].map((file) => readFileSync(here(`../../../../../core/frontend/src/${file}`), "utf8")).join("\n");
const PALETTE = JSON.parse(readFileSync(here("../../../../../core/backend/app/themes/_palettes/mizan.json"), "utf8")) as {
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

/** The brand, written out here on purpose: changing the default palette must fail this test. */
const BRAND = { light: { primary: "#651E2C", background: "#FAF6F0", "brand-deep": "#35151D" }, dark: { primary: "#D4626E", background: "#270F16" } };

describe("Mizan's own palette", () => {
  it("is the brand burgundy, and the default theme composes it", () => {
    const theme = JSON.parse(readFileSync(here("../../../../../core/backend/app/themes/mizan/theme.json"), "utf8")) as { palette: string };
    expect(theme.palette).toBe("mizan");
    expect(PALETTE.colors.light).toMatchObject(BRAND.light);
    expect(PALETTE.colors.dark).toMatchObject(BRAND.dark);
  });

  it("is what every app shows before a theme pack loads", () => {
    const root = block(CSS, ":root {\n  color-scheme");
    for (const [token, value] of Object.entries(PALETTE.colors.light)) expect(root[`--${token}`], `--${token}`).toBe(value);
  });

  it("no other palette's primary is written into the shared stylesheet", () => {
    expect(CSS.toLowerCase()).not.toMatch(/#(00a8e8|00171f|007ea7|33bdf0)\b/);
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
    expect(css).toContain("--primary-hover: #521723;");
    expect(css).toContain("--brand-deep: #35151D;");
    expect(css).toContain(`--sidebar: ${PALETTE.colors.light.sidebar};`);
    expect(css).toContain("--primary: #651E2C;");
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

describe("muted, the surface and the text", () => {
  const theme = CSS.match(/@theme[^{]*\{[^}]*\}/g)!.join("\n");

  it("bg-muted is the quiet surface and text-muted the quiet text", () => {
    // One name for both painted every bg-muted the text's grey (found 28 Dec 2026, there since October).
    expect(theme.match(/--color-muted:[^;]+;/g)).toEqual(["--color-muted: var(--muted);"]);
    expect(theme).toContain("--text-color-muted: var(--vk-muted);");
    expect(CSS).toContain("--vk-muted: var(--muted-foreground);");
  });
});
