// A new workspace starts on the platform's own theme (the approved identity), not on the first
// theme its business activity recommends. Recommendations are suggestions in the picker; the
// default is the one the product is judged by.
import { describe, expect, it } from "vitest";
import { PLATFORM_THEME, initialTheme } from "../onboardingTheme";

const full = (ids: string[]) => Object.fromEntries(ids.map((id) => [id, { id }]));

describe("the theme a new workspace starts on", () => {
  it("is the platform theme, whatever the activity recommends", () => {
    expect(initialTheme(full(["mizan", "ruby", "tangerine", "ocean"]), "mizan")).toBe("mizan");
    expect(PLATFORM_THEME).toBe("mizan");
  });

  it("keeps a pick the server still ships", () => {
    expect(initialTheme(full(["mizan", "cobalt"]), "cobalt")).toBe("cobalt");
  });

  it("falls back to the platform theme when the pick is gone", () => {
    expect(initialTheme(full(["mizan"]), "ruby")).toBe("mizan");
  });

  it("never invents a theme when the catalogue is empty", () => {
    expect(initialTheme(undefined, "cobalt")).toBe("cobalt");
    expect(initialTheme({}, "cobalt")).toBe("cobalt");
  });
});
