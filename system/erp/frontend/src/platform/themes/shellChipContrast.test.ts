// The sector chip is the shell's smallest text (9px bold). It drew primary text on a 20% tint of
// primary, so the Ruby theme rendered it at 1.42:1: red on red, unreadable. The rule now is that a
// chip's text and its background never come from the same token, and the pair it uses is one the
// palette registry guarantees (foreground on card). Pinned here, next to the palette tests.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const SHELL = readFileSync(resolve(__dirname, "../../components/AppShell.tsx"), "utf8");

/** Every className in the shell that renders chip-sized text. */
function chipClasses(): string[] {
  return SHELL.split("\n")
    .filter((line) => line.includes("text-chip-foreground") && line.includes("bg-chip"))
    .map((line) => (line.match(/className="([^"]+)"/) ?? [])[1])
    .filter((value): value is string => Boolean(value));
}

describe("shell chips", () => {
  it("never draw their text on their own tint", () => {
    const offenders = chipClasses().filter((classes) => {
      const text = [...classes.matchAll(/(?:^|\s)text-([a-z-]+)(?:\/\d+)?(?=\s|$)/g)].map((m) => m[1]);
      const bg = [...classes.matchAll(/(?:^|\s)bg-([a-z-]+)(?:\/\d+)?(?=\s|$)/g)].map((m) => m[1]);
      return text.some((t) => bg.includes(t));
    });
    expect(offenders).toEqual([]);
  });

  it("are the mockup's pill: fully rounded, 12px, no border", () => {
    // The approved mockup draws every chip as a pill with no outline. Shape and size only; the
    // colours are the derived pair above.
    const classes = chipClasses();
    expect(classes.length).toBeGreaterThan(0);
    for (const value of classes) {
      expect(value).toContain("rounded-full");
      expect(value).toContain("text-[12px]");
      expect(value).not.toContain("border");
    }
  });

  it("use the derived chip pair, which is checked at 4.5:1 for every palette", () => {
    const classes = chipClasses();
    expect(classes.length).toBeGreaterThan(0);
    for (const value of classes) {
      expect(value).toContain("bg-chip");
      expect(value).toContain("text-chip-foreground");
    }
  });
});
