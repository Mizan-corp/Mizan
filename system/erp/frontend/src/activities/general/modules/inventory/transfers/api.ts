// Transfers between branches: what the screens read and send (inventory/transfers on the server).
import { keepPreviousData, useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { STOCK_KEYS } from "../api";

export const HOME = "/inventory/transfers";
/** `MOVE`: who has the stock permission without SEND moves goods too, between the branches they work in. */
export const SEND = "operations", MOVE = `${SEND}|inventory`, DECIDE = "operations:approve";
export const SEE = `operations:receive|${MOVE}|${DECIDE}`;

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
  counted_there_at: string | null; known_there: boolean; counted_at_source_at: string | null; value: string | null;
}
export type EventKind = "sent" | "moved" | "received" | "part" | "short" | "took_back" | "found" | "stayed" | "lost" | "sent_more" | "miscounted";
export interface Event { kind: EventKind; at: string; by: string | null; quantities: Record<string, string>; responsible: string | null; note: string | null }
export interface Transfer extends Row { version: number; ended: boolean; note: string | null; lines: Line[]; events: Event[] }
export interface Page { items: Row[]; total: number; page: number; pages: number; value: string | null }
export interface Stock { product_id: string; counted: boolean; free: string }
export interface Where { places: (Place & { qty: string | null })[]; on_the_way: string; total: string | null }
interface AskLine { product_id: string; name: string; qty: number }
export interface Ask {
  id: string; doc_number: string; status: string | null; created_by: string | null; created_at: string;
  metadata: { from: string; to: string; from_id: string; to_id: string; items?: AskLine[]; approved_items?: AskLine[]; refused?: boolean; cancelled_at?: string };
}
/** What to prepare: what was approved, when it is less than what was asked. */
export const wanted = ({ metadata: { items = [], approved_items } }: Ask): AskLine[] =>
  (approved_items ? items.flatMap((i) => { const yes = approved_items.find((a) => a.product_id === i.product_id); return yes ? [{ ...i, qty: yes.qty }] : []; }) : items);
export interface AskedLine { product_id: string; name: string; name_en: string | null; unit: string; asked: string; approved: string | null; available: string | null }
export interface Request {
  id: string; number: string; status: "pending" | "approved" | "fulfilled" | "cancelled"; refused: boolean; from_place: Place; to_place: Place; asked_by: string; asked_at: string; mine: boolean;
  note: string | null; answered_by: string | null; answered_at: string | null; reason: string | null; lines: AskedLine[]; may: { answer: boolean; cancel: boolean; prepare: boolean };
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
/** The requests in one state, of the branches this person reads. */
export const useAsks = (status: "pending" | "approved" | "cancelled", enabled: boolean) => useQuery({
  queryKey: ["operations", "asks", status], enabled,
  queryFn: () => api.get<{ items: Ask[] }>("/operations/", { doc_type: "stock_request", status, page_size: 50 }).then((r) => r.items),
});
const ASKS = "/operations/stock-requests";
export const REQUESTS = `${HOME}/requests`;
export const useRequest = (id: string | null) => useQuery({ queryKey: ["operations", "request", id], enabled: !!id, queryFn: () => api.get<Request>(`${ASKS}/${id}`) });
/** Whether the branch has enough of each; nothing for who may not read it. */
export const useEnough = (branch: string, items: { product_id: string; qty: string }[]) => useQuery({
  queryKey: ["operations", "enough", branch, items], enabled: items.length > 0, placeholderData: keepPreviousData,
  queryFn: () => api.post<{ product_id: string; enough: boolean }[]>(`${ASKS}/enough`, { warehouse_id: branch, items }),
});
export const askFor = (body: { from_warehouse_id: string; to_warehouse_id: string; items: { product_id: string; qty: string }[]; notes: string | null; client_id: string }) => api.post<{ id: string }>("/operations/stock-request", body);
export const approve = (id: string, items: { product_id: string; qty: string }[]) => api.post<unknown>(`${ASKS}/${id}/approve`, { items });
export const endRequest = (id: string, reason: string | null) => api.post<unknown>(`${ASKS}/${id}/cancel`, { reason });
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
