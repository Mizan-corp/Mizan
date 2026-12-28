// A page with no workspace theme and no saved choice (the developer portal, the docs) wears
// Mizan's own palette. It used to start on slate, which mixed grey into the brand's burgundy.
import { afterEach, describe, expect, it, vi } from "vitest";

async function paletteWith(saved: string | null): Promise<string> {
  vi.resetModules();
  vi.stubGlobal("window", {});
  vi.stubGlobal("localStorage", { getItem: (key: string) => (key === "mizan.palette" ? saved : null), setItem: () => {} });
  // The theme mode reads <html>'s class when nothing is saved.
  vi.stubGlobal("document", { getElementById: () => null, documentElement: { setAttribute: () => {}, classList: { contains: () => false, add: () => {}, remove: () => {} } } });
  return (await import("@/stores/ui")).useUiStore.getState().palette;
}

afterEach(() => vi.unstubAllGlobals());

describe("the palette before any choice", () => {
  it("is Mizan's own", async () => {
    expect(await paletteWith(null)).toBe("mizan");
    expect(await paletteWith("not-a-palette")).toBe("mizan");
  });

  it("keeps a palette saved on the device", async () => {
    expect(await paletteWith("slate")).toBe("slate");
  });
});
