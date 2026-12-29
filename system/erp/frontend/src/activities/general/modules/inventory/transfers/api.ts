// Transfers between branches: what the screens read and send (inventory/transfers on the server).
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { STOCK_KEYS } from "../api";

export const HOME = "/inventory/transfers";
export const SEND = "operations", RECEIVE = `operations:receive|${SEND}`, DECIDE = "operations:approve";
export const SEE = `${RECEIVE}|${DECIDE}`;

export interface Place { id: string; name: string }
export interface Branch extends Place { mine: boolean; others_receive: boolean }
export type Status = "sent" | "partly" | "short" | "received" | "less" | "cancelled";
export interface Gap { name: string; name_en: string | null; unit: string; qty: string; extra: boolean }
export interface Row {
  id: string; number: string; status: Status; from_place: Place; to_place: Place; sent_by: string | null; sent_at: string;
  carrier: string | null; request_number: string | null; products: number; missing: number; value: string | null; gap: Gap | null;
  may: { receive: boolean; take_back: boolean; decide: boolean };
}
export interface Line {
  id: string; product_id: string; name: string; name_en: string | null; unit: string; batch_number: string | null; expiry_date: string | null;
  sent: string; arrived: string; back: string; lost: string; extra: string; on_the_way: string;
  counted_there_at: string | null; counted_at_source_at: string | null; value: string | null;
}
export type EventKind = "sent" | "moved" | "received" | "part" | "short" | "took_back" | "found" | "stayed" | "lost" | "sent_more" | "miscounted";
export interface Event { kind: EventKind; at: string; by: string | null; quantities: Record<string, string>; responsible: string | null; note: string | null }
export interface Transfer extends Row { version: number; ended: boolean; note: string | null; lines: Line[]; events: Event[] }
export interface Page { items: Row[]; total: number; page: number; pages: number; value: string | null }
export interface Stock { product_id: string; counted: boolean; free: string }
export interface Where { places: (Place & { qty: string | null })[]; on_the_way: string; total: string | null }
export interface Ask {
  id: string; doc_number: string;
  metadata: { from: string; to: string; from_id: string; to_id: string; items?: { product_id: string; name: string; qty: number }[] };
}

export const KEYS = { all: ["transfers"] as const, one: (id: string) => ["transfers", id] as const };
/** Whatever a transfer moves shows on these screens too. */
export const TOUCHED = [...KEYS.all, "operations", ...STOCK_KEYS];

export const useBranches = () => useQuery({ queryKey: [...KEYS.all, "branches"], queryFn: () => api.get<Branch[]>(`${HOME}/branches`) });
export const useOpen = (enabled = true) => useQuery({
  queryKey: [...KEYS.all, "open"], enabled, queryFn: () => api.get<Page>(HOME, { state: "open", page_size: 200 }), refetchInterval: 60_000,
});
export const usePast = () => useInfiniteQuery({
  queryKey: [...KEYS.all, "past"], initialPageParam: 1, queryFn: ({ pageParam }) => api.get<Page>(HOME, { state: "past", page: pageParam, page_size: 20 }),
  getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
});
/** The requests of other branches someone approved: goods to prepare. */
export const useAsks = (enabled: boolean) => useQuery({
  queryKey: ["operations", "asks"], enabled,
  queryFn: () => api.get<{ items: Ask[] }>("/operations/", { doc_type: "stock_request", status: "approved", page_size: 50 }).then((r) => r.items),
});
export const useTransfer = (id: string | null) => useQuery({ queryKey: KEYS.one(id ?? ""), enabled: !!id, queryFn: () => api.get<Transfer>(`${HOME}/${id}`) });
export const useStock = (branch: string, products: string[]) => useQuery({
  queryKey: [...KEYS.all, "stock", branch, [...products].sort()], enabled: !!branch && products.length > 0, placeholderData: keepPreviousData,
  queryFn: async () => ({ branch, of: new Map((await api.post<Stock[]>(`${HOME}/stock`, { warehouse_id: branch, product_ids: products })).map((s) => [s.product_id, s])) }),
});
export const useWhere = (product: string) => useQuery({ queryKey: [...KEYS.all, "where", product], queryFn: () => api.get<Where>(`${HOME}/where/${product}`) });

export interface SendBody { from_warehouse_id: string; to_warehouse_id: string; items: { product_id: string; qty: string }[]; carrier: string | null; arrived: boolean; client_id: string }
export const send = (body: SendBody) => api.post<Transfer>(HOME, body);
export const fulfil = (ask: string, b: SendBody) =>
  api.post<unknown>(`/operations/stock-requests/${ask}/fulfil`, { items: b.items, carrier: b.carrier, arrived: b.arrived, client_id: b.client_id });
export const receive = (id: string, body: { version: number; more_coming: boolean; client_id: string; lines: { line_id: string; qty: string; in_count: boolean | null }[] }) =>
  api.post<Transfer>(`${HOME}/${id}/receive`, body);
export const takeBack = (id: string, body: { version: number; client_id: string; counted: { line_id: string; in_count: boolean }[] }) => api.post<Transfer>(`${HOME}/${id}/take-back`, body);
export type Responsible = "carrier" | "sender" | "receiver" | "nobody";
export const decide = (id: string, body: { version: number; client_id: string; line_id: string; decision: EventKind; responsible: Responsible | null; in_count: boolean | null; note: string | null }) =>
  api.post<Transfer>(`${HOME}/${id}/decide`, body);
