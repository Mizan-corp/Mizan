// No screen asks which sector a workspace is in (PLAN E1-08, ADR-006): what it shows follows the
// installed modules (`hasModule`), the acting role's screens and the activity's own files (menu, terms,
// settings). A check on the sector's name breaks for a developer's activity and for a workspace that
// added or removed a module. Pure file scan of the ERP and the shared frontend.
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, resolve } from "node:path";

const SYSTEM = resolve(__dirname, "../../../..");
const ROOTS = [join(SYSTEM, "erp/frontend/src"), join(SYSTEM, "core/frontend/src")];

const NAME = String.raw`(?:\b(?:sector|business_type|businessType)\b)`;
const TEXT = String.raw`["'\`][\w-]*["'\`]`;
const CHECKS = [
  new RegExp(String.raw`${NAME}\s*\)?\s*[!=]==?\s*${TEXT}`),        // tenant.sector === "retail"
  new RegExp(String.raw`${TEXT}\s*[!=]==?\s*[\w.?!]*${NAME}`),      // "retail" === tenant?.sector
  new RegExp(String.raw`switch\s*\([^)]*${NAME}`),                  // switch (tenant.sector)
  new RegExp(String.raw`\.(?:includes|has)\(\s*[\w.?!]*${NAME}`),   // ["gym", "salon"].includes(tenant.sector)
];

const check = (line: string) => CHECKS.some((re) => re.test(line));

function sources(dir: string, out: string[] = []): string[] {
  for (const name of readdirSync(dir)) {
    if (name === "node_modules" || name === "dist") continue;
    const path = join(dir, name);
    if (statSync(path).isDirectory()) sources(path, out);
    else if (/\.tsx?$/.test(name) && !/\.test\.tsx?$/.test(name)) out.push(path);
  }
  return out;
}

describe("sector checks", () => {
  it("knows one when it sees it", () => {
    for (const line of [
      'const isHealthcare = tenant?.sector === "healthcare";', "if (sector !== 'retail') return null;",
      'if ("gym" === tenant.sector) x();', "switch (tenant?.business_type) {", '["gym", "salon"].includes(tenant?.sector)',
    ]) expect(check(line), line).toBe(true);
    for (const line of [
      "const badge = SECTOR_BADGES[tenant.sector];", 'if (hasModule("restaurant")) list.push(x);',
      "body: { sector: form.sector, name }", 'if (status === "open") return;',
    ]) expect(check(line), line).toBe(false);
  });

  it("no screen has one", () => {
    const found = ROOTS.flatMap((root) => sources(root)).flatMap((file) =>
      readFileSync(file, "utf8").split("\n").flatMap((line, i) =>
        check(line.replace(/\/\/.*$/, "")) ? [`${file.replace(SYSTEM + "/", "")}:${i + 1} ${line.trim().slice(0, 100)}`] : []));
    expect(found).toEqual([]);
  });
});
