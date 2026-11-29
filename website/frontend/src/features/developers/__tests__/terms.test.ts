/** The developer terms text: both languages tell the same story, and VERSION stays in sync with the backend gate. */
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { DEVELOPER_TERMS, TERMS_EFFECTIVE, TERMS_VERSION } from "../terms";

const REPO_ROOT = fileURLToPath(new URL("../../../../../../", import.meta.url));

describe("developer terms content", () => {
  it("exists in English and Arabic with the same sections in the same order", () => {
    const enIds = DEVELOPER_TERMS.en.sections.map((s) => s.id);
    const arIds = DEVELOPER_TERMS.ar.sections.map((s) => s.id);
    expect(enIds).toEqual(arIds);
    expect(enIds.length).toBe(9);
    for (const lang of ["en", "ar"] as const) {
      for (const section of DEVELOPER_TERMS[lang].sections) {
        expect(section.title.trim().length).toBeGreaterThan(0);
        expect(section.blocks.length).toBeGreaterThan(0);
      }
    }
  });

  it("keeps the settled decisions: Egypt/Cairo, one legal inbox, English controls", () => {
    const law = DEVELOPER_TERMS.en.sections.find((s) => s.id === "law");
    const text = JSON.stringify(law);
    expect(text).toContain("Egypt");
    expect(text).toContain("Cairo");
    expect(text).toContain("legal@allmizan.live");
    expect(text).toContain("English text controls");
    const lawAr = JSON.stringify(DEVELOPER_TERMS.ar.sections.find((s) => s.id === "law"));
    expect(lawAr).toContain("legal@allmizan.live");
  });

  it("says money comes in v2, not this version", () => {
    const money = JSON.stringify(DEVELOPER_TERMS.en.sections.find((s) => s.id === "money"));
    expect(money).toContain("v2");
    expect(money).toContain("no paid listings");
  });

  it("matches the backend TERMS_VERSION, so the gate and the page show one version", () => {
    const service = readFileSync(`${REPO_ROOT}system/core/backend/app/platform/developers/service.py`, "utf8");
    const m = service.match(/^TERMS_VERSION = "([^"]+)"/m);
    expect(m?.[1]).toBe(TERMS_VERSION);
    expect(TERMS_VERSION).toMatch(/^\d{4}-\d{2}$/);
    expect(TERMS_EFFECTIVE).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
