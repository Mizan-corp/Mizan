// The shop's customers at the till: today's, the new one and the payment take them from here.
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { deviceKey, isReachable, remembered, REMEMBERED, useConnection } from "@app/lib/connection";
import { kvGet, kvSet } from "@app/lib/deviceStore";

export interface PayCustomer { id: string; name: string; phone?: string | null; balance: string; credit_limit?: string | null }

/** What the server sends at once, by name: in a shop with more, the rest are looked for as they are typed. */
export const PAGE = 200;
/** And of those that match what is typed. */
export const FOUND = 50;
const LIST = ["pos-customers"], KEPT = 50;

/** The first page, on the device too. */
export const firstCustomers = () => remembered<PayCustomer[]>("/customers");

// Those past it that this till has sold to: kept on the device with it, so a regular one is there without a connection.
const pastKey = () => deviceKey("customers-past");
const past = async () => (await kvGet<PayCustomer[]>(pastKey()).catch(() => undefined)) ?? [];
const byId = (ids: string[]) => api.get<PayCustomer[]>(`/customers?${ids.map((id) => `ids=${id}`).join("&")}`, undefined, { timeoutMs: 8000 });

async function all(): Promise<PayCustomer[]> {
  const first = await firstCustomers();
  const more = (await past()).filter((c) => !first.some((x) => x.id === c.id));
  // Asked for again with the list: what one owes changes.
  return more.length ? [...first, ...(isReachable() ? await byId(more.map((c) => c.id)).catch(() => more) : more)] : first;
}

/** `sold`: whose sales are open or held here; one past the first page is asked for. */
export function useCustomers(enabled = true, sold: (string | null | undefined)[] = []) {
  const keep = useKeepCustomers();
  const list = useQuery({ queryKey: LIST, queryFn: all, enabled, ...REMEMBERED });
  const missing = list.data ? [...new Set(sold)].filter((id): id is string => !!id && !list.data.some((c) => c.id === id)).slice(0, KEPT) : [];
  useQuery({
    queryKey: ["pos-customers-by-id", ...missing], enabled: missing.length > 0, retry: false,
    queryFn: async () => { const them = await byId(missing); await keep(them); return them.length; },
  });
  return list;
}

/** Puts customers the first page may not have with it, on this device. */
export function useKeepCustomers() {
  const qc = useQueryClient();
  return async (them: PayCustomer[]): Promise<void> => {
    const others = (list: PayCustomer[]) => list.filter((x) => !them.some((c) => c.id === x.id));
    await kvSet(pastKey(), [...them, ...others(await past())].slice(0, KEPT)).catch(() => undefined);
    qc.setQueryData<PayCustomer[]>(LIST, (list) => list && [...others(list), ...them]);
  };
}

/** What is typed, among those past the first page. `unsure`: they couldn't be asked about. */
export function useCustomersPast(typed: string, list: PayCustomer[] | undefined) {
  const more = (list?.length ?? 0) >= PAGE, text = typed.trim();
  const reachable = useConnection((s) => s.reachable);
  const [asked, setAsked] = useState("");
  useEffect(() => { const id = setTimeout(() => setAsked(text), 300); return () => clearTimeout(id); }, [text]);
  const q = useQuery({
    queryKey: ["pos-customers-past", asked], enabled: more && reachable && !!asked, retry: false,
    queryFn: () => api.get<PayCustomer[]>("/customers", { search: asked, limit: FOUND }, { timeoutMs: 8000 }),
  });
  if (!more || !text) return { more, found: [], waiting: false, unsure: false };
  return { more, found: asked === text ? q.data ?? [] : [], waiting: reachable && (asked !== text || q.isFetching), unsure: !reachable || q.isError };
}
