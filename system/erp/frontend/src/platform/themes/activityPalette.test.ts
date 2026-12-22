// The activity screens wear the theme, not a private palette. A burgundy/cream literal that
// survives here is a colour the palette switch cannot reach, so the sweep is pinned by a scan.
// Stored data is not styling: the finance category swatches save a colour string per category,
// so those values stay as they are.
import { describe, expect, it } from "vitest";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, resolve } from "node:path";

const FRONTEND = resolve(__dirname, "../..");
const ACTIVITIES = join(FRONTEND, "activities");

// Burgundy brand and warm neutral literals that the theme tokens replaced.
const RETIRED = /#(651E2C|4A1520|521824|FAF6F0|706A60|E5DDD0|262321)\b/i;

// Colour values a user picks and the app stores, not a class the theme can swap.
const STORED_DATA = new Set(["general/modules/finance/components/CategoriesVendorsWorkspace.tsx"]);

function sources(dir: string, out: string[] = []): string[] {
  if (!existsSync(dir)) return out;
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) sources(p, out);
    else if (name.endsWith(".tsx") || name.endsWith(".ts")) out.push(p);
  }
  return out;
}

describe("activity screens use the theme palette", () => {
  it("no retired burgundy or cream literal is left in src/activities", () => {
    const offenders = sources(ACTIVITIES)
      .map((file) => relative(ACTIVITIES, file))
      .filter((file) => !STORED_DATA.has(file))
      .flatMap((file) => {
        const text = readFileSync(join(ACTIVITIES, file), "utf8");
        return text
          .split("\n")
          .map((line, i) => ({ line, n: i + 1 }))
          .filter(({ line }) => RETIRED.test(line))
          .map(({ line, n }) => `${file}:${n}: ${line.trim().slice(0, 120)}`);
      });
    expect(offenders).toEqual([]);
  });
});
