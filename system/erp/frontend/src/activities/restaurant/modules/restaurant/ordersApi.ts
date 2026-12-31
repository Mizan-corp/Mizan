// Orders and the kitchen: the calls to /restaurant/orders, /restaurant/kitchen and /restaurant/tickets.
import { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { checkConnection, REMEMBERED, remembered, useConnection } from "@app/lib/connection";
import { type How, keys, type Hall, type Menu, type Station } from "./setupApi";

export type Kind = "table" | "takeaway" | "delivery";
/** A dish or an option as the menu called it when it was sent, in both languages. */
export interface Named { name: string; name_en?: string | null }
export interface OrderLine extends Named {
  id: string; product_id: string; options: Named[]; note: string | null; qty: string;
  /** Of one, with its options, as it was when it was sent. */
  price: string;
  /** What it comes to on the bill, with its part of the discount and of the VAT added on top; and how much of it somebody paid for, by dish. */
  due: string; covered: string;
  state: "sent" | "ready" | "handed" | "cancelled"; sent_at: string; cancel_reason: string | null; cancelled_by: string | null;
}
/** The discount on a bill. `over`: dishes were cancelled after it, and it is more than who gave it could give (`most`). */
export interface Given { kind: "percent" | "amount"; value: string; off: string; by: string | null; at: string | null; over: boolean; most: string }
/** What one person paid of a bill that isn't finished. `left`: of it, when some went back since dishes were cancelled. */
export interface Share {
  id: string; number: number; amount: string; left: string; taken_at: string; taken_by: string | null; taken_by_name: string | null;
  payments: { method: string; amount: string; left: string; wallet: string | null }[]; lines: { id: string; qty: string }[];
}
export interface Order {
  id: string; kind: Kind; table_id: string | null; table: string | null; number: number; people: number | null; call_out: string | null; waiter: string | null; opened_at: string;
  state: "making" | "ready" | "made" | "bill" | "cancelled";
  /** There is something to say reached them. */
  to_carry: boolean;
  paid: boolean; handed_over: boolean;
  /** What they pay. `tax`: the part VAT adds to the prices, when they don't include it. */
  total: string; tax: string; lines: OrderLine[];
  /** The dishes, before a discount and that VAT. `bill_old`: the bill they have was printed without the discount, or with another. */
  before: string; discount: Given | null; bill_old: "without" | "other" | null;
  /** By its `shares`, before the last one pays. More than `total` when dishes were cancelled after they paid. */
  already_paid: string; shares: Share[];
}
/** `now`: the server's clock when it answered, so what was kept says how old it is. */
export interface Orders { now: string; orders: Order[] }
export interface TicketLine extends Named { id: string; options: Named[]; note: string | null; qty: string; cancelled: boolean }
export interface Ticket { id: string; station_id: string; kind: Kind; table: string | null; number: number; call_out: string | null; waiter: string | null; added: boolean; sent_at: string; lines: TicketLine[] }
export interface Kitchen { now: string; tickets: Ticket[]; last: Ticket | null }
/** Why a line didn't go. Nothing went with it. `price`: what one costs now. */
export interface Unsent { id: string; why: "gone" | "sold_out" | "no_price" | "price" | "options" | "sample"; name: string | null; price: string | null }
export interface SendBody {
  id: string; branch_id: string; table_id: string | null; people: number | null; call_out: string | null; samples: boolean;
  lines: { id: string; product_id: string; qty: string; options: string[]; note: string | null; price: string }[];
}
type Off = Pick<Given, "kind" | "value">;
/** `safe_id`: the bank account that took it. */
interface PaidBy { method: string; amount: string; wallet_id?: string | null; safe_id?: string | null }
/** `paid`: what the screen says was paid before, by shares. */
export interface PayBody { request_id: string; total: string; paid?: string; payments: PaidBy[]; customer_id: string | null; send?: SendBody; discount?: Off | null }
/** `already_recorded`: this payment had been recorded before, whatever it says now. */
export interface Paid { order: Order; sale_id: string; invoice_number: string; total: string; already_recorded: boolean; payments: PaidBy[] }

export interface Due { total: string; tax: string; before: string; off: string }

export const liveKeys = {
  orders: (branch: string) => ["restaurant", "orders", branch] as const,
  kitchen: (branch: string, station: string | null) => ["restaurant", "kitchen", branch, station] as const,
};

export const ordersApi = {
  send: (body: SendBody) => api.post<Order>("/restaurant/orders/send", body, { timeoutMs: 15_000 }),
  price: (body: SendBody, discount: Off | null = null) => api.post<Due>("/restaurant/orders/price", { ...body, discount }),
  give: (id: string, discount: Off | null) => api.put<Order>(`/restaurant/orders/${id}/discount`, { discount }),
  pay: (id: string, body: PayBody) => api.post<Paid>(`/restaurant/orders/${id}/pay`, body, { timeoutMs: 20_000 }),
  /** One person's share; `request_id` is its id from then on. */
  share: (id: string, body: { request_id: string; total: string; paid: string; amount: string; payments: PaidBy[]; lines: { id: string; qty: string }[] }) => api.post<Order>(`/restaurant/orders/${id}/shares`, body, { timeoutMs: 20_000 }),
  undo: (id: string, share: string, body: { request_id: string; reason: string }) => api.post<Order>(`/restaurant/orders/${id}/shares/${share}/back`, body),
  over: (id: string, body: { request_id: string; amount: string; share_id: string | null }) => api.post<Order>(`/restaurant/orders/${id}/over`, body),
  handOver: (id: string) => api.post<Order>(`/restaurant/orders/${id}/handed-over`),
  askBill: (id: string) => api.put<Order>(`/restaurant/orders/${id}/bill`, { asked: true }),
  callOut: (id: string, call_out: string | null) => api.put<Order>(`/restaurant/orders/${id}/call-out`, { call_out }),
  cancel: (id: string, line: string, body: { id: string; qty: string; reason: string }) => api.post<Order>(`/restaurant/orders/${id}/lines/${line}/cancel`, body),
  done: (ticket: string) => api.put<void>(`/restaurant/tickets/${ticket}/done`),
  callBack: (ticket: string) => api.del<void>(`/restaurant/tickets/${ticket}/done`),
};

export const onScreen = (how: How | null) => how === "screen" || how === "both";
export const onPaper = (how: How | null) => how === "paper" || how === "both";

const EVERY = 5000;

/** Asked again every few seconds. With no connection it keeps the last answer, and tries until the server is back. */
function useLive<T>(key: readonly unknown[], path: string, query: Record<string, string | undefined>) {
  const reachable = useConnection((s) => s.reachable);
  useEffect(() => {
    if (reachable) return;
    const again = setInterval(() => void checkConnection(), EVERY);
    return () => clearInterval(again);
  }, [reachable]);
  return { ...useQuery({ queryKey: key, queryFn: () => remembered<T>(path, query), refetchInterval: EVERY, ...REMEMBERED }), reachable };
}

export const useOrders = (branch: string) => useLive<Orders>(liveKeys.orders(branch), "/restaurant/orders", { branch_id: branch });
export const useKitchen = (branch: string, station: string | null) =>
  useLive<Kitchen>(liveKeys.kitchen(branch, station), "/restaurant/kitchen", { branch_id: branch, station_id: station ?? undefined });

/** The setup's own queries, kept on the device too: a waiter goes on writing when the internet drops. */
const kept = <T,>(key: readonly unknown[], path: string, branch: string) => ({ queryKey: key, queryFn: () => remembered<T>(path, { branch_id: branch }), ...REMEMBERED });
export const useMenu = (branch: string) => useQuery({ ...kept<Menu>(keys.menu(branch), "/restaurant/menu", branch), refetchInterval: 60_000 });
export const useStations = (branch: string) => useQuery(kept<{ stations: Station[] }>(keys.stations(branch), "/restaurant/stations", branch));
export const useHalls = (branch: string, on: boolean) => useQuery({ ...kept<{ halls: Hall[] }>(keys.halls(branch), "/restaurant/halls", branch), enabled: on });
