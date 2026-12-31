import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { addressOf, entriesOf, find, marked, offered, openAt } from "./search";
import type { SettingsAnswer, SettingsPageInfo, SettingsSection } from "./types";

// What is really declared, by every owner: people's words are to find it as it ships.
const APP = join(__dirname, "../../../../../core/backend/app");
const files = readdirSync(APP, { recursive: true, encoding: "utf-8" }).filter((f) => f.endsWith("/settings.json"));
const answer = { groups: [] as SettingsAnswer["groups"], pages: [] as SettingsPageInfo[], sections: [] as SettingsSection[], values: {}, now: {}, checks: [] } satisfies SettingsAnswer;
for (const file of files) {
  const owner = file.split("/").at(-2)!, { groups = [], pages = [], sections = [] } = JSON.parse(readFileSync(join(APP, file), "utf-8"));
  answer.groups.push(...groups);
  answer.pages.push(...pages);
  answer.sections.push(...sections.map((s: SettingsSection) => ({ ...s, settings: (s.settings ?? []).map((x) => ({ ...x, name: `${owner}.${x.key}` })) })));
}
// As the server gives them.
for (const list of [answer.groups, answer.pages, answer.sections] as { order?: number }[][]) list.sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
const entries = entriesOf(answer);
const first = (text: string) => find(entries, text)[0]?.id;

describe("search in the settings", () => {
  it("finds everything that is declared by its own name, in both languages", () => {
    expect(entries.length).toBeGreaterThan(30);
    const lost = entries.flatMap((e) => [e.title, e.title_en].filter((name) => !find(entries, name).includes(e)));
    expect(lost).toEqual([]);
  });

  it.each([
    ["طابعة", "printing.roll_width"], ["برنتر", "printing.roll_width"], ["printer", "printing.roll_width"], ["80", "printing.roll_width"], ["٨٠", "printing.roll_width"],
    ["خصم", "sales.allow_manual_discount"], ["الخصم", "sales.allow_manual_discount"], ["discount", "sales.allow_manual_discount"],
    ["شيفت", "pos.require_active_shift"], ["ورديه", "pos.require_active_shift"], ["shift", "pos.require_active_shift"],
    ["ضريبه القيمه", "settings.vat_registered"], ["vat", "settings.vat_registered"], ["عملة", "settings.currency"],
    ["موظف", "staff"], ["باسورد", "staff"], ["password", "staff"], ["فرع", "branches"], ["warehouse", "branches"], ["موديول", "modules"],
    ["الوان", "themes.theme"], ["ألوان", "themes.theme"],
    ["ريسيت", "sales.header_note"], ["سياسة الاسترجاع", "sales.footer_note"], ["returns policy", "website.returns"], ["شروط الصيانة", "repairs.terms"], ["warranty", "website.warranty"], ["ضمان", "website.warranty"], ["ضمان التصليح", "repairs.warranty_days"], ["توصيل", "delivery/zones"], ["شحن", "delivery/zones"], ["delivery", "delivery"], ["استلام من المحل", "website.pickup"], ["الجمعة", "website.closed_days"], ["a5", "repairs.paper"],
    ["المخزون", "stock"], ["till", "till"], ["receipts", "receipts"],
  ])("«%s» finds %s first", (text, id) => expect(first(text)).toBe(id));

  it("goes on finding it at every letter of the way", () => {
    for (const [text, id] of [["ورق الطابعة", "printing.roll_width"], ["الخصم وقت البيع", "sales.allow_manual_discount"], ["printer paper", "printing.roll_width"]]) {
      const lost = Array.from({ length: text.length - 1 }, (_, i) => text.slice(0, i + 2)).filter((part) => !find(entries, part, 99).some((e) => e.id === id));
      expect(lost).toEqual([]);
    }
  });

  it("forgives one wrong letter only when nothing else is found", () => {
    expect(first("طابغة")).toBe("printing.roll_width");
    expect(first("discuont")).toBeUndefined(); // two letters
    expect(first("discoumt")).toBe("sales.allow_manual_discount");
  });

  it("offers to try only what is found here as it is written, and three at most", () => {
    expect(offered(entries, ["قمر", "طابعة", "طابغة", "خصم", "ضريبة", "عملة"])).toEqual(["طابعة", "خصم", "ضريبة"]);
    expect(offered([], ["طابعة"])).toEqual([]);
  });

  it("needs every word, and finds nothing for nothing", () => {
    expect(find(entries, "طابعة موظف")).toEqual([]);
    expect(find(entries, "  ")).toEqual([]);
    expect(find(entries, "«»…")).toEqual([]);
  });

  it("opens a setting in its page, a panel in its page, and a page where it is", () => {
    const at = (id: string) => openAt(entries.find((e) => e.id === id)!);
    expect(at("printing.roll_width")).toBe("/settings/receipts?at=printing.roll_width");
    expect(at("themes.theme")).toBe("/settings/look?at=themes.theme");
    expect(at("staff")).toBe(addressOf(answer.pages.find((p) => p.id === "staff")!));
  });

  it("marks the words that were searched for, whatever their spelling", () => {
    expect(marked("عرض ورق الطابعة", "طابعه").filter((p) => p.hit).map((p) => p.text)).toEqual(["الطابعة"]);
    expect(marked("Printer paper width", "paper").filter((p) => p.hit).map((p) => p.text)).toEqual(["paper"]);
  });
});
