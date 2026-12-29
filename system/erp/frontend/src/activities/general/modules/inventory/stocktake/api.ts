// Stocktaking's part of the API (backend: inventory/routes/stocktakes.py).
import { useQuery } from "@tanstack/react-query";
import { api, isUnreachable } from "@/lib/api";
import { deviceKey, noteConnection, remembered, REMEMBERED } from "@app/lib/connection";
import { kvGet, kvSet } from "@app/lib/deviceStore";

const URL = "/inventory/stocktakes";
export const COUNT = "inventory:count|inventory:approve_count";
export const APPROVE = "inventory:approve_count";

export type Scope = "all" | "category" | "shelf" | "uncounted";
export interface Stocktake {
  id: string; number: number; warehouse_id: string; warehouse_name: string; scope: Scope; shelf: string | null;
  category_id: string | null; category_name: string | null; category_name_en: string | null;
  show_recorded: boolean; status: "open" | "approved" | "cancelled"; started_at: string; closed_at: string | null; closed_by_name: string | null;
  counted_by: string[]; products: number; net: string | null;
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
  /** The system's number: null when hidden (`shows_recorded` is false) or never counted in this branch. */
  recorded: string | null;
}
export interface Products { shows_recorded: boolean; products: CountedProduct[] }
export interface NewProduct { id: string; name: string; barcode: string | null; same_as: string | null }
export interface Entry { id: string; product_id: string; op: "add" | "set"; qty: string; round: number; counted_at: string }
export interface Sent { saved: string[]; refused: { id: string; reason: string }[]; products: { id: string; product_id: string }[]; late: boolean }

export type Ask = "slip" | "two_people" | "sold_while_counting" | "sold_more_than_counted";
export interface Line {
  product_id: string; name: string; name_en: string | null; unit: string; shelf_number: string | null;
  status: "first" | "difference" | "same" | "none_left" | "look" | "skipped"; ask: Ask | null; first: boolean;
  counted: string; expected: string | null; difference: string | null; on_hand: string; unit_cost: string; value: string;
  needs_price: boolean; needs_cost: boolean; sold_soon_after: boolean; by_person: Record<string, string>; last_at: string | null;
}
export interface Left { product_id: string; name: string; name_en: string | null; unit: string; shelf_number: string | null; recorded: string | null; none_left: boolean }
interface Sum { products: number; value: string }
export interface Review {
  id: string; number: number; status: Stocktake["status"]; version: string; first_time: boolean; lines: Line[]; left: Left[]; people: Person[];
  totals: { first: Sum; short: Sum; over: Sum; same: number; left_out: number }; not_counted: number; late: number;
}
export type Decision = "keep" | "skip" | "none" | null;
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
  queryKey: KEYS.one(id), queryFn: () => remembered<Stocktake & { people: Person[] }>(`${URL}/${id}`), refetchInterval: 30_000, ...REMEMBERED,
});
export const useReview = (id: string) => useQuery({ queryKey: KEYS.review(id), queryFn: () => api.get<Review>(`${URL}/${id}/review`) });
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
      const value = await api.get<Products>(`${URL}/${id}/products`, undefined, { timeoutMs: 20_000 });
      noteConnection(true);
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
export const send = (id: string, entries: Entry[], products: NewProduct[]) =>
  api.post<Sent>(`${URL}/${id}/entries`, { sent_at: new Date().toISOString(), entries, products }, { timeoutMs: 20_000 });
export const sayDone = (id: string, user?: string) => api.post<void>(`${URL}/${id}/done${user ? `?user_id=${user}` : ""}`);
export const recount = (id: string, product: string) => api.post<{ round: number }>(`${URL}/${id}/recount/${product}`);
export const cancel = (id: string) => api.post<unknown>(`${URL}/${id}/cancel`);
export const decide = (id: string, items: { product_id: string; decision: Decision }[]) => api.put<Review>(`${URL}/${id}/decisions`, { items });
export const approve = (id: string, version: string) => api.post<Review>(`${URL}/${id}/approve`, { version });
