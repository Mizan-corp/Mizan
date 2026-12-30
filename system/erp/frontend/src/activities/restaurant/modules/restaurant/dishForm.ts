// A dish as its panel edits it: amounts stay as typed until they are saved, and are read by readAmount.
import { D, readAmount } from "@/lib/format";
import { amountProblem } from "@app/lib/amount";
import type { Choice, Dish, DishBody, Group, Menu, Section } from "./setupApi";

/** `name_en`: what an English screen says instead of the name; "" for none. `was`: both as they were when the panel opened. */
interface Names { name: string; name_en: string; was?: { name: string; name_en: string } }
export interface Row extends Names { key: string; id?: string; price: string }
export interface GroupForm extends Names { key: string; id?: string; pick: "one" | "any"; rows: Row[] }
export interface DishForm extends Names {
  price: string; section: string; ready: boolean; sizes: Row[]; groups: GroupForm[];
  /** The station it goes to against its section; "" for its section's own. */
  station: string;
}

let made = 0;
const key = () => `n${++made}`;
/** "45.00" → "45", "12.50" stays: a box opens with what a person would have written. */
const plain = (price: string | null | undefined) => (price == null ? "" : D(price).isInteger() ? D(price).toFixed(0) : D(price).toFixed(2));
export const row = (name = "", price = ""): Row => ({ key: key(), name, name_en: "", price });
export const newGroup = (pick: "one" | "any", name: string): GroupForm => ({ key: key(), name, name_en: "", pick, rows: pick === "one" ? [row(), row()] : [row()] });

const opened = (x: { name: string; name_en?: string | null }): Names => { const was = { name: x.name, name_en: x.name_en ?? "" }; return { ...was, was }; };
/** The Arabic name was changed here and the English one, which said the old one, wasn't. */
export const enBehind = (x: Names) => !!x.was && !!x.name_en.trim() && x.name_en === x.was.name_en && x.name.trim() !== x.was.name.trim();

/** Anything on the dish has an English name: itself, a size, a group or an option. */
export const anyEnglish = (f: DishForm) => [f, ...f.sizes, ...f.groups, ...f.groups.flatMap((g) => g.rows)].some((x) => !!x.name_en.trim());

export const sectionName = (sections: Section[], id: string | null | undefined) => sections.find((s) => s.id === id)?.name ?? "";

export function openDish(dish: Dish, menu: Menu): DishForm {
  const rows = (choices: Choice[], free: string) =>
    choices.map((c) => ({ key: c.id, id: c.id, ...opened(c), price: D(c.price).isZero() ? free : plain(c.price) }));
  const groups = dish.groups.map((id) => menu.groups.find((g) => g.id === id)).filter((g): g is Group => !!g);
  return {
    ...opened(dish), price: plain(dish.price), section: sectionName(menu.sections, dish.section_id), ready: !dish.made_here,
    sizes: rows(dish.sizes, ""), groups: groups.map((g) => ({ key: g.id, id: g.id, ...opened(g), pick: g.pick, rows: rows(g.choices, "") })),
    station: dish.station_id ?? "",
  };
}

const twin = (rows: Row[]) => {
  const names = rows.map((r) => r.name.trim().toLowerCase()).filter(Boolean);
  return names.some((n, i) => names.indexOf(n) !== i);
};
const unread = (price: string) => !!amountProblem(price);

/** What is still to be written or put right before the dish can be saved (keys of restaurantStrings). */
export function dishProblems(f: DishForm): string[] {
  const out: string[] = [];
  if (!f.name.trim()) out.push("اسم الصنف");
  if (!f.sizes.length && unread(f.price)) out.push("السعر بالأرقام");
  if (f.sizes.some((s) => !s.name.trim() || !readAmount(s.price, 2)?.gt(0))) out.push("اسم وسعر كل حجم");
  if (twin(f.sizes)) out.push("اسم مختلف لكل حجم");
  if (f.groups.some((g) => !g.name.trim())) out.push("اسم المجموعة");
  if (f.groups.some((g) => !g.rows.length || g.rows.some((r) => !r.name.trim()))) out.push("اسم كل إضافة");
  if (f.groups.some((g) => g.rows.some((r) => unread(r.price)))) out.push("سعر الإضافة بالأرقام");
  if (f.groups.some((g) => twin(g.rows))) out.push("اسم مختلف لكل إضافة");
  return out;
}

const amount = (typed: string) => readAmount(typed, 2)?.toFixed(2) ?? null;

export function dishBody(f: DishForm, branch: string, stations: boolean): DishBody {
  return {
    name: f.name.trim(), name_en: f.name_en.trim() || null, section: f.section.trim() || null, made_here: !f.ready,
    price: f.sizes.length ? null : amount(f.price),
    sizes: f.sizes.map((s) => ({ id: s.id, name: s.name.trim(), name_en: s.name_en.trim() || null, price: amount(s.price)! })),
    groups: f.groups.map((g) => ({ id: g.id, name: g.name.trim(), name_en: g.name_en.trim() || null, pick: g.pick, choices: g.rows.map((r) => ({ id: r.id, name: r.name.trim(), name_en: r.name_en.trim() || null, price: amount(r.price) ?? "0" })) })),
    ...(stations ? { station: { branch_id: branch, station_id: f.station || null } } : {}),
  };
}
