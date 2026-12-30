// A day or a month is never cut out of toISOString(): it says the day in London, which until 2 am in Cairo (3 am in
// summer) is yesterday, and on the 1st last month. The finance page did it, so for two hours of every night its period
// ended the day before (QA, 30 Dec 2026). `today()`, `daysFrom()` and `today().slice(0, 7)` are in core's lib/format.
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

const REPO = join(__dirname, "../../../../../..");
const FRONTENDS = ["system/core/frontend", "system/erp/frontend", "system/site-runtime", "website/frontend", "owner/frontend", "admin/frontend", "installer/setup"];
// These count from noon of a day that is already known, where London has the same day.
const COUNTS_FROM_A_DAY = ["system/core/frontend/src/lib/format.ts", "system/core/frontend/src/components/app/date-field.tsx"];
const CUT = /\.to(ISOString|JSON)\(\)\s*\??\.\s*(slice|substring|substr|split|replace|replaceAll|match)\(/;
// A moment the server sent, by its name: `date()` and `dateTime()` in core's lib/format write its day.
const SENT = /\w(_(at|after|until|since)|At)\b\)?\s*[?!]?\.\s*((slice|substring|substr)\(0,\s*(4|7|10)\)|split\(["']T["']\))/;

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? (/^(node_modules|dist|build|target|\..*)$/.test(e.name) ? [] : files(join(dir, e.name)))
      : /\.(tsx?|jsx?|mjs|cjs)$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [join(dir, e.name)] : []);
}

describe("today and this month", () => {
  it("are Cairo's in every frontend", () => {
    const found = FRONTENDS.filter((f) => existsSync(join(REPO, f))).flatMap((f) => files(join(REPO, f)))
      .filter((file) => [CUT, SENT].some((rule) => rule.test(readFileSync(file, "utf8")))).map((file) => relative(REPO, file).replaceAll("\\", "/"));
    expect(found.sort()).toEqual([...COUNTS_FROM_A_DAY].sort());
  });

  it("are caught when they are London's", () => {
    for (const line of ["new Date().toISOString().slice(0, 10)", "d.toISOString().substring(0, 7)", 'now.toISOString().split("T")[0]', "at.toJSON().slice(0, 10)", "new Date()\n  .toISOString()\n  .slice(0, 10)"]) {
      expect(CUT.test(line), line).toBe(true);
    }
    for (const line of ["r.purge_after.slice(0, 10)", 'r.purge_after?.slice(0, 10) ?? ""', 'row.created_at.split("T")[0]', "(sale.sold_at).substring(0, 7)", "openedAt.slice(0, 10)"]) {
      expect(SENT.test(line), line).toBe(true);
    }
    for (const line of ["{ sent_at: new Date().toISOString() }", "today().slice(0, 7)", "sale.date.slice(0, 10)", "day.expires_on.slice(0, 7)", "date(r.purge_after)"]) expect(CUT.test(line) || SENT.test(line), line).toBe(false);
  });
});
