// A dish as its panel edits it: amounts stay as typed until they are saved, and are read by readAmount.
import { D, readAmount } from "@/lib/format";
import { amountProblem } from "@app/lib/amount";
import type { Dish, DishBody, Group, Menu, Section } from "./setupApi";

export interface Row { key: string; id?: string; name: string; price: string }
export interface GroupForm { key: string; id?: string; name: string; pick: "one" | "any"; rows: Row[] }
export interface DishForm {
  name: string; price: string; section: string; ready: boolean; sizes: Row[]; groups: GroupForm[];
  /** The station it goes to against its section; "" for its section's own. */
  station: string;
}

let made = 0;
const key = () => `n${++made}`;
/** "45.00" → "45", "12.50" stays: a box opens with what a person would have written. */
const plain = (price: string | null | undefined) => (price == null ? "" : D(price).isInteger() ? D(price).toFixed(0) : D(price).toFixed(2));
export const row = (name = "", price = ""): Row => ({ key: key(), name, price });
export const newGroup = (pick: "one" | "any", name: string): GroupForm => ({ key: key(), name, pick, rows: pick === "one" ? [row(), row()] : [row()] });

export const sectionName = (sections: Section[], id: string | null | undefined) => sections.find((s) => s.id === id)?.name ?? "";

export function openDish(dish: Dish, menu: Menu): DishForm {
  const rows = (choices: { id: string; name: string; price: string }[], free: string) =>
    choices.map((c) => ({ key: c.id, id: c.id, name: c.name, price: D(c.price).isZero() ? free : plain(c.price) }));
  const groups = dish.groups.map((id) => menu.groups.find((g) => g.id === id)).filter((g): g is Group => !!g);
  return {
    name: dish.name, price: plain(dish.price), section: sectionName(menu.sections, dish.section_id), ready: !dish.made_here,
    sizes: rows(dish.sizes, ""), groups: groups.map((g) => ({ key: g.id, id: g.id, name: g.name, pick: g.pick, rows: rows(g.choices, "") })),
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
    name: f.name.trim(), section: f.section.trim() || null, made_here: !f.ready,
    price: f.sizes.length ? null : amount(f.price),
    sizes: f.sizes.map((s) => ({ id: s.id, name: s.name.trim(), price: amount(s.price)! })),
    groups: f.groups.map((g) => ({ id: g.id, name: g.name.trim(), pick: g.pick, choices: g.rows.map((r) => ({ id: r.id, name: r.name.trim(), price: amount(r.price) ?? "0" })) })),
    ...(stations ? { station: { branch_id: branch, station_id: f.station || null } } : {}),
  };
}
