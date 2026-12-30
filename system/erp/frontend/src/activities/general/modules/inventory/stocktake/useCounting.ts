// The counting screen's data: the products with what is counted of them, and what a scan or a number does.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useConnection } from "@app/lib/connection";
import { useAuth } from "@/stores/auth";
import { KEYS, keepProducts, type NewProduct, type Products, sayHere, useProducts } from "./api";
import { heldOfOthers, keep, loadQueue, sendQueue, useQueue } from "./queue";
import { type Counted, view, withSent } from "./tally";

const SOON = 400, AGAIN = 10_000, STILL_HERE = 30_000;

/** Sends what waits on this device: shortly after each entry, and again until it gets through. */
export function useSender(): { waiting: number; send: () => Promise<void>; made: Map<string, string> } {
  const user = useAuth((s) => s.user?.id ?? "");
  const client = useQueryClient();
  const entries = useQueue((q) => q.entries);
  const reachable = useConnection((s) => s.reachable);
  const [made, setMade] = useState<Map<string, string>>(() => new Map());
  const waiting = entries.filter((e) => e.user_id === user && !e.refused).length;

  const go = useCallback(() => sendQueue(user, (stocktake, sent, answer) => {
    if (answer.products.length) setMade((m) => new Map([...m, ...answer.products.map((p) => [p.id, p.product_id] as const)]));
    // A reading of the list that left before this answer would bring the old numbers back.
    void client.cancelQueries({ queryKey: KEYS.products(stocktake) });
    client.setQueryData<Products>(KEYS.products(stocktake), (data) => {
      const next = data && withSent(data, sent, answer);
      if (next) keepProducts(stocktake, next);
      return next;
    });
    void client.invalidateQueries({ predicate: ({ queryKey: [all, id, part] }) => all === KEYS.all[0] && (id === "overview" || part === "review") });
    if (answer.products.length || answer.late) void client.invalidateQueries({ queryKey: KEYS.one(stocktake) });
  }), [client, user]);

  useEffect(() => void loadQueue(), []);
  useEffect(() => {
    if (!waiting || !user) return;
    const soon = setTimeout(go, SOON), again = setInterval(go, AGAIN);
    return () => { clearTimeout(soon); clearInterval(again); };
  }, [waiting, user, go, reachable]);
  return { waiting, send: go, made };
}

/** Says that the count is open on this phone and how much it holds, so nobody approves without knowing of it. */
function useHere(stocktake: string, me: string) {
  const client = useQueryClient();
  const loaded = useQueue((q) => q.loaded), reachable = useConnection((s) => s.reachable);
  const opened = useRef(false);
  useEffect(() => {
    if (!loaded || !me) return;
    const say = async () => {
      const { entries } = useQueue.getState(), first = !opened.current;
      const mine = entries.filter((e) => e.stocktake_id === stocktake && e.user_id === me && !e.refused).length;
      try {
        await sayHere(stocktake, first, mine, heldOfOthers(entries, me, stocktake).map(({ user_id, waiting }) => ({ user_id, waiting })));
        opened.current = true;
        if (first) void client.invalidateQueries({ queryKey: KEYS.one(stocktake), exact: true });
      } catch { /* no connection, or the count is gone: the page says so itself */ }
    };
    void say();
    const again = setInterval(say, STILL_HERE);
    return () => clearInterval(again);
  }, [stocktake, me, loaded, reachable, client]);
}

export function useCounting(stocktake: string) {
  const me = useAuth((s) => s.user?.id ?? ""), name = useAuth((s) => s.user?.full_name);
  useHere(stocktake, me);
  const query = useProducts(stocktake);
  const sender = useSender();
  const client = useQueryClient(), reachable = useConnection((s) => s.reachable), away = useRef(false);
  useEffect(() => { // back in reach with all of it sent: what the others counted meanwhile is read at once
    if (!reachable) away.current = true;
    else if (away.current && !sender.waiting) {
      away.current = false;
      void client.invalidateQueries({ queryKey: KEYS.products(stocktake) });
    }
  }, [reachable, sender.waiting, client, stocktake]);
  const entries = useQueue((q) => q.entries);
  const mine = useMemo(() => entries.filter((e) => e.stocktake_id === stocktake), [entries, stocktake]);
  const products = useMemo(() => view(query.data?.products ?? [], mine, sender.made, query.data?.has), [query.data, mine, sender.made]);

  const count = (p: Pick<Counted, "id" | "round" | "elsewhere">, op: "add" | "set", qty: string, product?: NewProduct) => {
    // More of a product named here a moment ago, and maybe not sent yet: it goes with its name again.
    const named = product ?? mine.find((e) => e.product_id === p.id && e.product)?.product;
    const elsewhere = op === "set" && p.elsewhere ? p.elsewhere[me] ?? "0" : undefined;
    keep({ stocktake_id: stocktake, user_id: me, user_name: name, product_id: p.id, op, qty, round: p.round, product: named, elsewhere });
  };
  /** The product an id stands for now: one named here gets its own once the server has it. */
  const find = (id: string | null) => (id ? products.get(sender.made.get(id) ?? id) ?? products.get(id) : undefined);
  return { me, query, products, count, find, refused: mine.filter((e) => e.refused && e.user_id === me), held: heldOfOthers(entries, me, stocktake), ...sender };
}
