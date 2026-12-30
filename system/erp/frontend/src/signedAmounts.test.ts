// A sign typed in front of an amount («−» then money()) lands on the number's right beside «ج.م». Use signedMoney(),
// <Money sign>, or give the negative amount itself: they keep the sign with its number.
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const ROOTS = [__dirname, join(__dirname, "../../../core/frontend/src")];
/** The clinic lane is mending its own; take the file out once that is in. */
const WAITING = ["PayPanel.tsx"];

const CALL = String.raw`(?:money|moneyIn|moneyEGP|moneyText|formatMoney|formatCurrency)\(`;
const TYPED = [
  String.raw`[−+-]\s*\$?\{\s*${CALL}`, // −${money(x)}, − {money(x)}
  String.raw`["'\x60][−+-]\s?["'\x60]\s*(?:\+\s*|(?::\s*["'\x60]{2}\s*)?\}\s*\$?\{\s*)${CALL}`, // "−" + money(x), {out ? "−" : ""}{money(x)}
  String.raw`\b\w*sign\}\s*\$?\{\s*${CALL}`, // {sign}{money(x)}, {minus ? "−" : sign}{money(x)}
  String.raw`(?:[−+-]|["'][−+-]["']\s*\})\s*<Money\b`, // − <Money …>
].map((rule) => new RegExp(rule, "i"));
const typed = (text: string) => TYPED.some((rule) => rule.test(text));

describe("the sign of an amount", () => {
  it("is refused when typed in front of it", () => {
    for (const bad of ["`−${moneyIn(row.paid, cur)}`", '<b>− {money(x)}</b>', '"-" + money(x)', '{out ? "+" : "−"}{money(x)}', '{out ? "−" : ""}{money(x)}', "{l.sign}{money(x)}", '{l.sign === "-" ? "−" : l.sign}{moneyIn(x, cur)}', "<>+ <Money value={x} /></>"]) expect(typed(bad), bad).toBe(true);
    for (const good of ['signedMoney("−", x)', '<Money sign="−" value={x} />', "`${a} — ${money(x)}`", "money(D(x).neg())", "a + money(x)"]) expect(typed(good), good).toBe(false);
  });

  it("is typed nowhere in the app", () => {
    const found = ROOTS.flatMap((root) => (readdirSync(root, { recursive: true }) as string[])
      .filter((file) => /\.tsx?$/.test(file) && !/\.test\.tsx?$/.test(file))
      .filter((file) => typed(readFileSync(join(root, file), "utf8"))));
    expect(found.filter((file) => !WAITING.some((name) => file.endsWith(name)))).toEqual([]);
  });
});
