// A message (toast) may lie over an open window's dark layer: its background is solid, and its words read at 4.5 to 1 or
// better in every kind, in every shipped palette, light and dark.
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";

const SRC = resolve(__dirname, "../..");
const PALETTES = resolve(SRC, "../../backend/app/themes/_palettes");
const UI = readFileSync(resolve(SRC, "components/ui.tsx"), "utf8");
const LOOK = UI.slice(UI.indexOf("const TINTED"), UI.indexOf("const ToastCtx"));

type Rgb = number[];
type Colors = Record<string, string>;
const mix = (a: Rgb, b: Rgb, part: number): Rgb => a.map((v, i) => v * part + b[i] * (1 - part));

/** #rrggbb or oklch(l c h), as red, green and blue from 0 to 1. */
function rgb(color: string): Rgb {
  if (/^#[0-9a-f]{6}$/i.test(color)) return [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16) / 255);
  const m = /^oklch\(([\d.]+) ([\d.]+) ([\d.]+)\)$/.exec(color);
  if (!m) throw new Error(`cannot read ${color}`);
  const [l, c, h] = [+m[1], +m[2], (+m[3] * Math.PI) / 180];
  const [a, b] = [c * Math.cos(h), c * Math.sin(h)];
  const L = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3, M = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3, S = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [4.0767416621 * L - 3.3077115913 * M + 0.2309699292 * S, -1.2684380046 * L + 2.6097574011 * M - 0.3413193965 * S, -0.0041960863 * L - 0.7034186147 * M + 1.707614701 * S]
    .map((v) => Math.min(1, Math.max(0, v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055)));
}

function contrast(a: Rgb, b: Rgb): number {
  const light = (c: Rgb) => c.map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4)).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const [x, y] = [light(a), light(b)].sort((p, q) => q - p);
  return (x + 0.05) / (y + 0.05);
}

const part = (pattern: RegExp): number => Number(pattern.exec(LOOK)?.[1]) / 100;
const INK = Number(/:root \{\s*--status-ink: (\d+)%/.exec(readFileSync(resolve(SRC, "styles.css"), "utf8"))?.[1]) / 100;
const read = (file: string) => JSON.parse(readFileSync(resolve(PALETTES, file), "utf8")) as { colors: { light: Colors; dark: Colors } };

describe("a message over an open window", () => {
  it("has a solid background in every kind", () => {
    expect(LOOK).toMatch(/success:.*TINTED[\s\S]*error:.*TINTED[\s\S]*warning:.*TINTED[\s\S]*info:.* bg-popover /);
    expect(LOOK).not.toMatch(/\bbg-[a-z-]+\/\d+/);
    expect(LOOK).not.toMatch(/transparent|opacity-/);
  });

  it("reads at 4.5 to 1 in every palette", () => {
    const tint = { light: part(/ ?"?bg-\[color-mix\(in_srgb,var\(--tint\)_(\d+)%,var\(--card\)\)\]/), dark: part(/dark:bg-\[color-mix\(in_srgb,var\(--tint\)_(\d+)%,var\(--card\)\)\]/) };
    const words = part(/dark:text-\[color-mix\(in_srgb,var\(--tint\)_(\d+)%,white\)\]/);
    const own = read("mizan.json").colors, faint: string[] = [];
    const files = readdirSync(PALETTES).filter((f) => f.endsWith(".json"));
    expect(files.length).toBeGreaterThan(10);
    for (const file of files) for (const mode of ["light", "dark"] as const) {
      const c = { ...own.light, ...(mode === "dark" ? own.dark : {}), ...read(file).colors[mode] };
      const seen: Record<string, number> = { info: contrast(rgb(c["popover-foreground"]), rgb(c.popover)) };
      for (const kind of ["success", "destructive", "warning"]) {
        const text = mode === "light" ? mix(rgb(c[kind]), [0, 0, 0], INK) : mix(rgb(c[kind]), [1, 1, 1], words);
        seen[kind] = contrast(text, mix(rgb(c[kind]), rgb(c.card), tint[mode]));
      }
      for (const [kind, ratio] of Object.entries(seen)) if (!(ratio >= 4.5)) faint.push(`${file} ${mode} ${kind} ${ratio.toFixed(2)}`);
    }
    expect(faint).toEqual([]);
  });
});
