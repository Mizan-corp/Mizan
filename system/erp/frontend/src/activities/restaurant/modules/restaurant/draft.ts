// What a waiter wrote and hasn't reached the kitchen yet. It is kept on the device, so closing the page loses nothing.
import { useCallback, useState } from "react";
import { D } from "@/lib/format";
import { deviceKey } from "@app/lib/connection";
import { newLocalId } from "@app/lib/offline";
import type { Named, SendBody, Unsent } from "./ordersApi";
import type { Dish, Group } from "./setupApi";

export interface DraftLine {
  id: string; product_id: string; name: string; name_en?: string | null;
  /** Ids of what was picked, and how it reads under the name. */
  options: string[]; picked: Named[];
  note: string; price: string; qty: number;
  /** It was sent and no answer came: the kitchen may have it, so it can only be sent again as it is. */
  tried?: boolean;
}
export interface Draft { id: string; people: number | null; call_out?: string; lines: DraftLine[] }
export interface Picks { size: string | null; options: string[]; note: string; qty: number }

const none = (): Draft => ({ id: newLocalId(), people: null, lines: [] });
const place = (branch: string, at: string) => deviceKey(`restaurant.draft.${branch}.${at}`);

function read(key: string): Draft {
  try {
    return (JSON.parse(localStorage.getItem(key) ?? "null") as Draft | null) ?? none();
  } catch {
    return none();
  }
}

function write(key: string, draft: Draft) {
  try {
    if (draft.lines.length || draft.people) localStorage.setItem(key, JSON.stringify(draft));
    else localStorage.removeItem(key);
  } catch {
    // Private mode or a full disk: the order lives on the page only.
  }
}

/** `at`: the table, the order, or "new". */
export function useDraft(branch: string, at: string) {
  const key = place(branch, at);
  const [draft, setDraft] = useState(() => read(key));
  const change = useCallback((how: (d: Draft) => Draft) => setDraft((d) => { const next = how(d); write(key, next); return next; }), [key]);
  const clear = useCallback(() => change(none), [change]);
  return { draft, change, clear };
}

/** «كام فرد؟», asked before the order page opens. */
export const setPeople = (branch: string, at: string, people: number | null) => { const key = place(branch, at); write(key, { ...read(key), people }); };

/** The groups that ask something on this dish, its sizes aside. */
export const groupsOf = (dish: Dish, groups: Group[]): Group[] => dish.groups.map((id) => groups.find((g) => g.id === id)).filter((g): g is Group => !!g && g.choices.length > 0);

export function priceOf(dish: Dish, groups: Group[], picks: Pick<Picks, "size" | "options">): string {
  const base = dish.sizes.find((s) => s.id === picks.size)?.price ?? dish.price;
  return groupsOf(dish, groups).flatMap((g) => g.choices).filter((c) => picks.options.includes(c.id)).reduce((sum, c) => sum.plus(D(c.price)), D(base)).toFixed(2);
}

export function add(draft: Draft, dish: Dish, groups: Group[], picks: Picks): Draft {
  const choices = [...dish.sizes, ...groupsOf(dish, groups).flatMap((g) => g.choices)].filter((c) => c.id === picks.size || picks.options.includes(c.id));
  const line = { product_id: dish.id, name: dish.name, name_en: dish.name_en, options: choices.map((c) => c.id), picked: choices.map((c) => ({ name: c.name, name_en: c.name_en })), note: picks.note.trim(), price: priceOf(dish, groups, picks) };
  const same = draft.lines.find((x) => !x.tried && x.product_id === line.product_id && x.note === line.note && x.price === line.price && x.options.join() === line.options.join());
  return same ? { ...draft, lines: draft.lines.map((x) => (x === same ? { ...x, qty: x.qty + picks.qty } : x)) }
    : { ...draft, lines: [...draft.lines, { ...line, id: newLocalId(), qty: picks.qty }] };
}

/** One more or one less of a line; the last one takes it off. */
export const step = (draft: Draft, id: string, by: number): Draft =>
  ({ ...draft, lines: draft.lines.map((x) => (x.id === id && !x.tried ? { ...x, qty: x.qty + by } : x)).filter((x) => x.qty > 0) });

export const totalOf = (lines: { price: string; qty: number | string }[]): string => lines.reduce((sum, x) => sum.plus(D(x.price).times(D(x.qty))), D(0)).toFixed(2);

export const bodyOf = (draft: Draft, branch_id: string, table_id: string | null, order: string | null, samples: boolean): SendBody => ({
  id: order ?? draft.id, branch_id, table_id, people: draft.people, call_out: draft.call_out?.trim() || null, samples,
  lines: draft.lines.map((x) => ({ id: x.id, product_id: x.product_id, qty: String(x.qty), options: x.options, note: x.note || null, price: x.price })),
});

/** It may have arrived: it can only go again as it is. */
export const tried = (draft: Draft): Draft => ({ ...draft, lines: draft.lines.map((x) => ({ ...x, tried: true })) });

/** What is left to write once these lines are on an order that is closed to more: a new order. */
export const without = (draft: Draft, lines: { id: string }[]): Draft => ({ ...none(), lines: draft.lines.filter((x) => !lines.some((y) => y.id === x.id)).map((x) => ({ ...x, tried: undefined })) });

/** What can still go: a dish that can't is left out, and one whose price changed takes the new one. */
export const mend = (draft: Draft, unsent: Unsent[]): Draft => ({
  ...draft,
  lines: draft.lines.flatMap((x) => {
    const why = unsent.find((u) => u.id === x.id);
    if (!why || why.why === "sample") return [x];
    return why.why === "price" && why.price ? [{ ...x, price: why.price }] : [];
  }),
});
