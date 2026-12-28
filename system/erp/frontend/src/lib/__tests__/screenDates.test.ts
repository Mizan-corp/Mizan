// Every date on an ERP screen is written by lib/format (dateTime, date, formatTime, dayMonth, longDate).
// A screen that called toLocaleString("ar-EG") itself got «28/12/2026» with hidden marks that fell apart
// in a number cell, Arabic-Indic digits beside Latin ones, or, with "ar-SA", a Hijri date (28 Dec 2026).
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { describe, expect, it } from "vitest";

const SRC = join(__dirname, "../..");
const CORE = join(SRC, "../../../core/frontend/src");
// The site's Studios write dates in the language of what is being edited, not of the screen.
const STUDIO = /^platform\/site\/(studio|simple)\//;
// Prototypes that #569 deletes; a folder that is gone needs no exception, so this list only shrinks.
const PROTOTYPES = new RegExp("^activities/(agency|agriculture|banking|construction|consulting|energy|entertainment|food|government|gym|hotel|insurance|legal"
  + "|logistics|maintenance|manufacturing|petroleum|pharmaceuticals|printing|property|salon|travel|warehousing|wholesale)/");
// toLocaleString is also how numbers are written: only one on a date counts. "en-CA" writes the
// YYYY-MM-DD that date fields and the API take, which nobody reads; without arguments it only names the time zone.
const RAW = [
  /\.toLocale(Date|Time)String\(/,
  /Date\([^()]*(\([^()]*\))?[^()]*\)\.toLocaleString\(/,
  /Intl\.DateTimeFormat\((?!"en-CA"|\))/,
];

function files(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? files(join(dir, e.name)) : /\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) ? [join(dir, e.name)] : []);
}
const raw = (root: string, skip: (path: string) => boolean) => files(root).flatMap((file) => {
  const path = relative(root, file);
  if (skip(path)) return [];
  return readFileSync(file, "utf8").split("\n").flatMap((line, i) => (RAW.some((r) => r.test(line)) ? [`${path}:${i + 1}`] : []));
});

describe("dates on the ERP's screens", () => {
  it("are all written by lib/format", () => {
    expect(raw(SRC, (p) => STUDIO.test(p) || PROTOTYPES.test(p))).toEqual([]);
    expect(raw(CORE, (p) => p === "lib/format.ts")).toEqual([]);
  });

  it("are caught when a screen writes its own", () => {
    for (const line of ['{new Date(sale.created_at).toLocaleString("ar-EG")}', 'd.toLocaleDateString("ar-SA")', "x.toLocaleTimeString()",
      'new Intl.DateTimeFormat("ar-EG", { dateStyle: "long" })', "new Date(Date.parse(at)).toLocaleString()"]) {
      expect(RAW.some((r) => r.test(line)), line).toBe(true);
    }
    for (const line of ['total.toLocaleString("en-US")', 'new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" })', "dateTime(sale.created_at)"]) {
      expect(RAW.some((r) => r.test(line)), line).toBe(false);
    }
  });
});
