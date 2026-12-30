// @vitest-environment jsdom
// One Arabic text has one English in the shared words. With two, whichever screen was opened first chose for all of them: a
// supplier's «الرصيد» read "Stock" once the products had been open, and a word to type was not the word asked for («مسح»).
// A screen that says it differently passes its own to useErpText.
import { readFileSync, readdirSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { describe, expect, it, vi } from "vitest";

const said = vi.hoisted(() => [] as Record<string, string>[]);
vi.mock("@app/lib/erpStrings", async (original) => ({ ...(await original<object>()), addErpStrings: (more: Record<string, string>) => { said.push(more); } }));

const SRC = resolve(__dirname, "..");
const all = (readdirSync(SRC, { recursive: true }) as string[]).filter((f) => /\.tsx?$/.test(f) && !/\.test\.|(^|\/)lib\/erpStrings\.ts$/.test(f));
const files = all.filter((f) => /\baddErpStrings\(/.test(readFileSync(join(SRC, f), "utf8")));

describe("the shared English words", () => {
  it("give an Arabic text one English", async () => {
    expect(files.length).toBeGreaterThan(40);
    for (const f of files) await import(/* @vite-ignore */ join(SRC, f));
    const english = new Map<string, Set<string>>();
    for (const words of said) for (const [ar, en] of Object.entries(words)) english.set(ar, (english.get(ar) ?? new Set()).add(en));
    expect(english.size).toBeGreaterThan(2500);
    const two = [...english].filter(([, en]) => en.size > 1).map(([ar, en]) => ({
      ar, en: [...en], in: files.filter((f) => readFileSync(join(SRC, f), "utf8").includes(`"${ar}"`)).map((f) => relative(".", f)) }));
    expect(two, "keep it out of addErpStrings where it is said differently, and pass it to useErpText there").toEqual([]);
  }, 240_000);

  it("leave what a module says its own way to the list it exports, passed wherever such a word is used", async () => {
    const lists: { at: string; name: string; words: string[] }[] = [];
    for (const f of files) for (const [name, words] of Object.entries(await import(/* @vite-ignore */ join(SRC, f)) as object))
      if (/_WORDS$/.test(name)) lists.push({ at: join(SRC, f).replace(/\.tsx?$/, ""), name, words: Object.keys(words as object) });
    expect(lists.length).toBeGreaterThan(2);
    const without = all.flatMap((f) => {
      const code = readFileSync(join(SRC, f), "utf8");
      const from = [...code.matchAll(/^import .*"(\.{1,2}\/[^"]+|@app\/[^"]+)";/gm)].map(([, x]) => x!.startsWith("@app/") ? join(SRC, x!.slice(5)) : resolve(SRC, dirname(f), x!));
      return lists.filter((l) => from.includes(l.at) && !code.includes(l.name) && l.words.some((w) => code.includes(`t("${w}"`))).map((l) => `${f}: ${l.name}`);
    });
    expect(without, "useErpText(<the list>): without it the screen says the other screens' English").toEqual([]);
  }, 240_000);
});
