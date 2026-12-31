// Stocktaking's part of the API (backend: inventory/routes/stocktakes.py).
import { useQuery } from "@tanstack/react-query";
import { api, isUnreachable } from "@/lib/api";
import { deviceKey, noteConnection, remembered, REMEMBERED } from "@app/lib/connection";
import { kvGet, kvSet } from "@app/lib/deviceStore";
import { heard } from "./clock";
import { phoneId, type PhoneKind, phoneKind } from "./phone";

const URL = "/inventory/stocktakes";
export const COUNT = "inventory:count|inventory:approve_count";
export const APPROVE = "inventory:approve_count", BOOKS = "reports:finance";

export type Scope = "all" | "category" | "shelf" | "uncounted";
export interface Stocktake {
  id: string; number: number; warehouse_id: string; warehouse_name: string; scope: Scope; shelf: string | null;
  category_id: string | null; category_name: string | null; category_name_en: string | null;
  show_recorded: boolean; status: "open" | "approved" | "cancelled"; started_at: string; closed_at: string | null; closed_by_name: string | null;
  counted_by: string[]; products: number; net: string | null; late: number;
}
/** A phone that hasn't said «خلّصت»: what it may still hold isn't in the numbers. */
export interface Phone {
  user_id: string; full_name: string; device_id: string; kind: PhoneKind; opened_at: string; last_seen_at: string; last_entry_at: string | null; waiting: number;
}
export interface Person { user_id: string; full_name: string; last_entry_at: string | null; done_at: string | null }
export interface Shelf { shelf_number: string | null; products: number; counted: number; last_counted_at: string | null }
export interface Group extends Shelf { category_id: string | null; name: string | null; name_en: string | null }
export interface Overview {
  products: number; counted: number; unfinished: number; groups: Group[]; shelves: Shelf[]; open: (Stocktake & { planned: number }) | null;
}
export interface CountedProduct {
  id: string; name: string; name_en: string | null; code: string | null; barcode: string | null; barcodes: string[]; unit: string | null;
  shelf_number: string | null; round: number; planned: boolean; counted: Record<string, string>; last_at: string | null;
  /** Of this person's own number: what their other phones counted. Missing in what was kept before phones were told apart. */
  elsewhere?: Record<string, string>;
  /** The system's number: null when hidden (`shows_recorded` is false) or never counted in this branch. */
  recorded: string | null;
}
export interface Products { now?: string; shows_recorded: boolean; products: CountedProduct[];
  /** This device's last entries that are in these numbers, for one it still holds: its answer was lost, or the page closed before it. */
  has?: string[];
}
export interface NewProduct { id: string; name: string; barcode: string | null; same_as: string | null }
export interface Entry { id: string; product_id: string; op: "add" | "set"; qty: string; round: number; counted_at: string;
  /** Of a typed number: what the person's other phones showed then. It replaces the rest. */
  elsewhere?: string;
  /** What places it when this device's clock has changed since (clock.ts). */
  age?: number; heard_at?: string; heard_by?: string;
}
export interface Sent { saved: string[]; refused: { id: string; reason: string }[]; products: { id: string; product_id: string }[]; late: boolean; now?: string }

export type Ask = "slip" | "two_people" | "sold_while_counting" | "sold_more_than_counted" | "none_left_phones_out";
export interface Line {
  product_id: string; name: string; name_en: string | null; unit: string; shelf_number: string | null;
  status: "first" | "difference" | "same" | "none_left" | "look" | "skipped"; ask: Ask | null; first: boolean;
  counted: string; expected: string | null; difference: string | null;
  /** How much of the difference corrects opening stock nobody had counted: not in the profit. */
  to_opening: string; on_hand: string; unit_cost: string; value: string;
  needs_price: boolean; needs_cost: boolean; sold_soon_after: boolean; by_person: Record<string, string>; last_at: string | null;
  /** Where it was counted apart, for «two_people»: a person and their phone, or all of a person's phones (`kind` null). */
  parts: { user_id: string; kind: PhoneKind | null; qty: string }[];
  /** Goods of a transfer the balance doesn't have, which this count may. `received`: someone received them since and said it does. */
  coming: { transfer_id: string; number: string; qty: string; received: boolean }[];
}
export interface Left { product_id: string; name: string; name_en: string | null; unit: string; shelf_number: string | null; recorded: string | null; none_left: boolean }
interface Sum { products: number; value: string }
export interface Review {
  id: string; number: number; status: Stocktake["status"]; version: string; first_time: boolean; lines: Line[]; left: Left[]; people: Person[];
  totals: { first: Sum; short: Sum; over: Sum; same: number; left_out: number }; not_counted: number; late: number;
  /** False: started before phones were known, so others than `phones` may hold counts. */
  phones_known: boolean;
  /** Open: those not finished, but for this one. Approved: those it was approved without. */
  phones: Phone[];
  late_lines: LateLine[];
  /** Who approved or cancelled it, and when. */
  closed_by_name: string | null; closed_at: string | null;
}
/** A product counts of which arrived after the stocktake was closed: they change nothing until he says so. */
export interface LateLine {
  product_id: string; name: string; name_en: string | null; unit: string; shelf_number: string | null;
  approved: string | null; counted: string; by_person: Record<string, string>; last_at: string;
  /** How many counts came after: what he decides about. */
  entries: number;
  /** In the branch now (null: never counted there), and what it would be if they are added. */
  balance: string | null; would_be: string; blocked: "counted_since" | "sold_more" | null;
  /** Null: still to decide. */
  decision: "added" | "left" | null; decided_by: string | null; decided_at: string | null; difference: string | null;
}
export type Decision = "keep" | "skip" | "none" | "gone" | null;
export interface Unfinished { product_id: string; name: string; name_en: string | null; unit: string; qty: string | null; retail_price: string; cost: string }
export interface HistoryEvent { at: string; what: string; qty: string; who: string | null; ref: string | null }

export const KEYS = {
  all: ["stocktakes"] as const,
  one: (id: string) => ["stocktakes", id] as const,
  products: (id: string) => ["stocktakes", id, "products"] as const,
  review: (id: string) => ["stocktakes", id, "review"] as const,
};

export const useOverview = (branch: string | null) => useQuery({
  queryKey: [...KEYS.all, "overview", branch], queryFn: () => remembered<Overview>(`${URL}/overview`, { warehouse_id: branch! }),
  enabled: !!branch, refetchInterval: 30_000, ...REMEMBERED,
});
export const usePast = (branch: string | null, enabled: boolean) => useQuery({
  queryKey: [...KEYS.all, "past", branch], queryFn: () => api.get<Stocktake[]>(URL, { warehouse_id: branch! }), enabled: !!branch && enabled,
});
export const useStocktake = (id: string) => useQuery({
  queryKey: KEYS.one(id), queryFn: () => remembered<Stocktake & { people: Person[]; phones: Phone[] }>(`${URL}/${id}`), refetchInterval: 30_000, ...REMEMBERED,
});
export const useReview = (id: string) => useQuery({
  queryKey: KEYS.review(id), queryFn: () => api.get<Review>(`${URL}/${id}/review`, { device_id: phoneId() }),
  refetchInterval: (q) => (q.state.data?.status !== "open" ? false : q.state.data.phones.length ? 15_000 : 30_000), // what they still hold may arrive, or one may go offline
});
export const useUnfinished = (branch: string | null, enabled = true) => useQuery({
  queryKey: [...KEYS.all, "unfinished", branch], enabled: !!branch && enabled,
  queryFn: () => api.get<{ products: Unfinished[] }>(`${URL}/unfinished`, { warehouse_id: branch! }).then((r) => r.products),
});
export const useHistory = (id: string, product: string) => useQuery({
  queryKey: [...KEYS.one(id), "history", product],
  queryFn: () => api.get<{ events: HistoryEvent[] }>(`${URL}/${id}/history/${product}`).then((r) => r.events),
});

const kept = (id: string) => deviceKey(`stocktake|${id}`);
/** The products stay on the device with what is counted of them, so scanning goes on without a connection. */
export const keepProducts = (id: string, value: Products) => void kvSet(kept(id), value).catch(() => undefined);
export const useProducts = (id: string) => useQuery({
  queryKey: KEYS.products(id), refetchInterval: 20_000, ...REMEMBERED,
  queryFn: async () => {
    try {
      const value = await api.get<Products>(`${URL}/${id}/products`, { device_id: phoneId() }, { timeoutMs: 20_000 });
      noteConnection(true);
      heard(value.now);
      keepProducts(id, value);
      return value;
    } catch (e) {
      if (!isUnreachable(e)) throw e;
      noteConnection(false);
      const last = await kvGet<Products>(kept(id)).catch(() => undefined);
      if (last) return last;
      throw e;
    }
  },
});

export const start = (body: { warehouse_id: string; scope: Scope; category_id?: string; shelf?: string; show_recorded: boolean }) => api.post<{ id: string }>(URL, body);
/** `waiting`: how many this phone still holds after these. */
export const send = (id: string, entries: Entry[], products: NewProduct[], waiting: number) =>
  api.post<Sent>(`${URL}/${id}/entries`, { sent_at: new Date().toISOString(), device_id: phoneId(), device_kind: phoneKind(), waiting, entries, products }, { timeoutMs: 20_000 });
/** The count is open on this phone, which holds this much of it: this person's, and of who was signed in before. */
export const sayHere = (id: string, opened: boolean, waiting: number, others: { user_id: string; waiting: number }[]) =>
  api.post<void>(`${URL}/${id}/here`, { device_id: phoneId(), device_kind: phoneKind(), opened, waiting, others }, { timeoutMs: 8000 });
export const sayDone = (id: string) => api.post<void>(`${URL}/${id}/done`, { device_id: phoneId() });
export const recount = (id: string, product: string) => api.post<{ round: number }>(`${URL}/${id}/recount/${product}`);
export const cancel = (id: string) => api.post<unknown>(`${URL}/${id}/cancel`);
export const decide = (id: string, items: { product_id: string; decision: Decision; counted?: string }[]) => api.put<Review>(`${URL}/${id}/decisions?device_id=${phoneId()}`, { items });
/** What becomes of a product's counts that came after the approval, about the `entries` he saw. */
export const settleLate = (id: string, l: LateLine, decision: "added" | "left") => api.post<Review>(`${URL}/${id}/late/${l.product_id}`, { decision, entries: l.entries });
export const approve = (id: string, version: string, withoutPhones: boolean) =>
  api.post<Review>(`${URL}/${id}/approve`, { version, device_id: phoneId(), without_phones: withoutPhones });
