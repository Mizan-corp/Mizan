// @vitest-environment jsdom
import { describe, expect, it } from "vitest";
import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import {
  SECTOR_OPTIONS,
  SECTOR_MODULES_MAP,
  SECTOR_PRIMARY_ROUTES,
  SECTOR_BADGES,
  getSectorModules,
  getSectorDefaultFeatures,
} from "../plans";

describe("Sector and Module Mapping (Anti-Regression)", () => {
  it("healthcare sector loads only medical and clinic modules", () => {
    const modules = getSectorModules("healthcare");
    const moduleIds = modules.map((m) => m.id);

    expect(moduleIds).toContain("healthcare_clinic");

    // Must NEVER include cross-sector irrelevant modules
    expect(moduleIds).not.toContain("recipe_bom");
    expect(moduleIds).not.toContain("kitchen_kds");
    expect(moduleIds).not.toContain("tuition_fees");
    expect(moduleIds).not.toContain("school_buses");
  });

  it("restaurant sector loads dining, KDS and recipe BOM", () => {
    const modules = getSectorModules("restaurant");
    const moduleIds = modules.map((m) => m.id);

    expect(moduleIds).toContain("restaurant");
    expect(moduleIds).toContain("kitchen_kds");
    expect(moduleIds).toContain("recipe_bom");
    expect(moduleIds).not.toContain("healthcare_clinic");
    expect(moduleIds).not.toContain("tuition_fees");
  });

  it("school sector loads student affairs and tuition fees", () => {
    const modules = getSectorModules("school");
    const moduleIds = modules.map((m) => m.id);

    expect(moduleIds).toContain("school");
    expect(moduleIds).toContain("tuition_fees");
    expect(moduleIds).toContain("school_buses");
    expect(moduleIds).not.toContain("healthcare_clinic");
    expect(moduleIds).not.toContain("recipe_bom");
  });

  it("pharmacy sector loads the pharmacy and its batches", () => {
    const moduleIds = getSectorModules("pharmacy").map((m) => m.id);
    expect(moduleIds).toContain("pharmacy");
    expect(moduleIds).toContain("batches");
    expect(moduleIds).not.toContain("tuition_fees");
  });

  it("all defined sectors have corresponding primary routes and modules", () => {
    for (const sector of SECTOR_OPTIONS) {
      const sectorKey = sector.value;
      expect(SECTOR_MODULES_MAP[sectorKey], `Sector modules map missing for: ${sectorKey}`).toBeDefined();
      expect(SECTOR_PRIMARY_ROUTES[sectorKey], `Primary route missing for sector: ${sectorKey}`).toBeDefined();
      expect(SECTOR_PRIMARY_ROUTES[sectorKey]).toMatch(/^\/[a-z0-9_-]+(\/[a-z0-9_-]+)*$/);

      const modules = getSectorModules(sectorKey);
      expect(modules.length, `Modules list empty for sector: ${sectorKey}`).toBeGreaterThan(0);

      const defaults = getSectorDefaultFeatures(sectorKey);
      expect(defaults.length, `Default features empty for sector: ${sectorKey}`).toBeGreaterThan(0);
    }
  });
});

// Sign-up shows a card for every activity it offers (PLAN E1-08, sf9). electrical, tiles and paint
// were offered with no card, and the cards' tags were mixed or said nothing («Retail-POS» in Arabic,
// «ملفات وتأمين»). Each card has one plain line in Arabic and in English saying what the owner gets.
const ACTIVITIES = resolve(__dirname, "../../../../backend/app/activities");
const offered = readdirSync(ACTIVITIES, { withFileTypes: true })
  .filter((d) => d.isDirectory() && !d.name.startsWith("_") && d.name !== "general")
  .flatMap((d) => {
    try {
      return [JSON.parse(readFileSync(join(ACTIVITIES, d.name, "activity.json"), "utf8"))];
    } catch {
      return [];
    }
  })
  .filter((a) => a.offered !== false);

describe("Sign-up's cards", () => {
  it("reads the catalogue", () => {
    expect(offered.map((a) => a.id)).toEqual(expect.arrayContaining(
      ["electrical", "healthcare", "paint", "pharmacy", "plumbing", "retail", "tiles"]));
  });

  it.each(offered.map((a) => [a.id, a] as const))("%s has its own card, named as in the catalogue", (id, activity) => {
    const card = SECTOR_OPTIONS.find((s) => s.value === id);
    expect(card, "no card").toBeDefined();
    expect(card!.label.split("(")[0].trim()).toBe(activity.name);
    expect(card!.label_en).toBe(activity.name_en);
    expect(SECTOR_MODULES_MAP[id]?.length, "no modules").toBeGreaterThan(0);
    expect(SECTOR_BADGES[id], "no badge in the ERP's header").toBeTruthy();
  });

  it.each(offered.map((a) => [a.id] as const))("%s says what the owner gets in one line per language", (id) => {
    const { tagline, tagline_en } = SECTOR_OPTIONS.find((s) => s.value === id)!;
    expect(tagline).toMatch(/[\u0600-\u06FF]/);
    expect(tagline).not.toMatch(/[A-Za-z]/);
    expect(tagline_en).toMatch(/[A-Za-z]/);
    expect(tagline_en).not.toMatch(/[\u0600-\u06FF]/);
    expect(Math.max(tagline!.length, tagline_en!.length)).toBeLessThanOrEqual(80);
  });
});

// The setup's last step lists what the workspace starts with. It had switches that did nothing (the
// activity's own modules are always installed) and entries that are no module, or are only planned:
// loyalty points, buy one get one, lab orders, pipe diameters.
const general = JSON.parse(readFileSync(join(ACTIVITIES, "general/activity.json"), "utf8")).modules as string[];

describe("What a new workspace starts with", () => {
  it.each(offered.map((a) => [a.id, a] as const))("%s lists only modules it gets, in both languages", (id, activity) => {
    const gets = new Set([...general, ...activity.modules]);
    const list = getSectorModules(id);
    expect(list.map((m) => m.id).filter((m) => !gets.has(m))).toEqual([]);
    expect(new Set(list.map((m) => m.id)).size).toBe(list.length);
    // Everything the activity adds to every shop's modules is on the list.
    expect(activity.modules.filter((m: string) => !list.some((l) => l.id === m))).toEqual([]);
    for (const m of list) {
      expect(`${m.label} ${m.desc}`).not.toMatch(/[A-Za-z]/);
      expect(m.label_en && m.desc_en, m.id).toBeTruthy();
      expect(`${m.label_en} ${m.desc_en}`).not.toMatch(/[\u0600-\u06FF]/);
    }
  });
});
