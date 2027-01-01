// Who has paid of a table's bill so far, and giving money back: one person's share, or what they paid over the bill once
// dishes were cancelled.
import { useId, useState } from "react";
import type Decimal from "decimal.js";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { Button, Modal, Spinner, useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { cn } from "@/lib/utils";
import { D, formatTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { newLocalId } from "@app/lib/offline";
import { liveKeys, type Order, type Orders, ordersApi, type Share } from "../ordersApi";
import { leftOf } from "../split";
import { beside, filled, mainButton, plain, useNth } from "./orderParts";
import { ORDER_WORDS } from "../orderStrings";
import { pressOf } from "./Pay";
import { Why } from "./Why";

const WAY: Record<string, string> = { cash: "كاش", wallet: "محفظة", bank: "بنك" };

export function useShareWords() {
  const { t, tf } = useErpText();
  const { nth } = useNth();
  const ways = (s: Share) => [...new Set(s.payments.map((p) => (p.method === "wallet" && p.wallet ? p.wallet : t(WAY[p.method] ?? p.method))))].join(t(" و"));
  return { nth, ways, paid: (s: Share) => tf("{who} دفع {amount}", { who: nth(s.number), amount: plain(s.amount) }), how: (s: Share, more?: string | false) => beside(ways(s), formatTime(s.taken_at), more) };
}

/** The server's answer is on every screen at once, without waiting for the next look. Without an answer, it looks again. */
export function useNewest(branch: string) {
  const qc = useQueryClient();
  return (o?: Order) => {
    if (o) qc.setQueryData<Orders>(liveKeys.orders(branch), (was) => was && { ...was, orders: was.orders.map((x) => (x.id === o.id ? o : x)) });
    void qc.invalidateQueries({ queryKey: liveKeys.orders(branch) });
  };
}

function Undo({ order, share, onDone, onClose }: { order: Order; share: Share; onDone: (o: Order) => void; onClose: () => void }) {
  const { tf } = useErpText();
  const { nth, ways } = useShareWords();
  const { toast } = useToast();
  const [request_id] = useState(newLocalId);
  const [why, setWhy] = useState("");
  const undo = useMutation({ mutationFn: () => ordersApi.undo(order.id, share.id, { request_id, reason: why.trim() }), onSuccess: (o) => { onDone(o); onClose(); }, onError: (e) => toast("error", (e as Error).message) });
  return (
    <Modal open onClose={onClose} title={tf("ترجّع فلوس {who}؟", { who: nth(share.number) })}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (why.trim().length > 1) undo.mutate(); }}>
        <p>{tf("هياخد {amount} {way}، والترابيزة هتبقى عليها المبلغ ده تاني.", { amount: plain(share.left), way: ways(share) })}</p>
        <Why options={["غلط في المبلغ", "هيدفع بطريقة تانية", "حد تاني هيدفع"]} value={why} onChange={setWhy} />
        <Button type="submit" className="h-12 text-base" disabled={why.trim().length < 2 || undo.isPending}>{undo.isPending && <Spinner />}{tf("رجّع {amount}", { amount: plain(share.left) })}</Button>
      </form>
    </Modal>
  );
}

/** Each one who paid. Whoever took it may give it back while his shift is open, and so may someone who returns sales. */
export function Shares({ order, onNewest }: { order: Order; onNewest: (o: Order) => void }) {
  const { t, tf } = useErpText(ORDER_WORDS);
  const words = useShareWords();
  const me = useAuth((s) => s.user?.id), returns = useAuth((s) => s.can("sales:return"));
  const [undoing, setUndoing] = useState<Share | null>(null);
  if (order.paid || !order.shares.length) return null;
  return (
    <>
      <ul className="divide-y divide-border/70 border-b border-border/70">
        {order.shares.map((s) => (
          <li key={s.id} className="flex min-h-14 items-center gap-3 py-1.5">
            <Check className="size-5 shrink-0 text-success-ink" aria-hidden />
            <span className="min-w-0 flex-1"><b className="block font-semibold">{words.paid(s)}</b>
              <small className="block text-sm text-muted-foreground">{words.how(s, D(s.left).lt(s.amount) && tf("رجع له {n}", { n: plain(D(s.amount).minus(s.left).toFixed(2)) }))}</small></span>
            {(returns || s.taken_by === me) && <Button type="button" variant="outline" className="h-11 shrink-0" aria-label={tf("رجّع فلوس {who}", { who: words.nth(s.number) })} onClick={() => setUndoing(s)}>{t("رجّعها")}</Button>}
          </li>
        ))}
      </ul>
      {undoing && <Undo order={order} share={undoing} onDone={onNewest} onClose={() => setUndoing(null)} />}
    </>
  );
}

/** «ليهم 83»: more was paid than the bill is now. `box` stands over the dishes, `button` where paying does: it gives the money
 * back and, when a bill is left, closes it. Nobody is picked beforehand. */
export function useOwedBack({ order, onNewest, onDone }: { order: Order | null; onNewest: (o?: Order) => void; onDone: (said: string) => void }) {
  const { t, tf } = useErpText(ORDER_WORDS);
  const { toast } = useToast();
  const pays = useAuth((s) => s.can("pos"));
  const [who, setWho] = useState<string | null>(null);
  const [press, setPress] = useState(newLocalId);
  const over = order && !order.paid ? leftOf(order).neg() : D(0);
  const alone = (order?.shares ?? []).filter((s) => D(s.left).gte(over));
  const picked = alone.find((s) => s.id === who);
  const give = useMutation({
    mutationFn: async () => {
      const amount = over.toFixed(2), said = { amount: plain(amount) };
      const now = await ordersApi.over(order!.id, { request_id: press, amount, share_id: picked?.id ?? null });
      setPress(newLocalId());
      onNewest(now);
      if (D(now.total).gt(0)) await ordersApi.pay(order!.id, { request_id: pressOf(order!.id), total: now.total, paid: now.already_paid, payments: [], customer_id: null })
        .catch((e) => { toast("success", tf("رجّعت لهم {amount}", said)); throw e; });
      return tf("رجّعت لهم {amount}، والحساب اتقفل", said);
    },
    onSuccess: onDone,
    onError: (e) => { toast("error", (e as Error).message); onNewest(); },
  });
  if (!order || over.lte(0)) return { box: null, button: null };
  const box = <Owed order={order} over={over} alone={pays ? alone : null} who={who} onPick={setWho} />;
  const button = pays && (
    <button type="button" className={cn(mainButton, filled, "justify-between")} disabled={give.isPending || (alone.length > 0 && !picked)} onClick={() => give.mutate()}>
      <span>{D(order.total).gt(0) ? t("رجّع واقفل الحساب") : t("رجّعها")}</span><span className="num text-2xl lg:text-3xl">{plain(over.toFixed(2))}</span>
    </button>
  );
  return { box, button };
}

/** A phone has the order twice, the wide one hidden, so each has its own group of circles. */
function Owed({ order, over, alone, who, onPick }: { order: Order; over: Decimal; alone: Share[] | null; who: string | null; onPick: (share: string) => void }) {
  const { t, tf } = useErpText();
  const words = useShareWords();
  const group = useId();
  let rest = over;
  const parts = !alone || alone.length ? [] : [...order.shares].reverse().flatMap((s) => { const n = D(s.left).lt(rest) ? D(s.left) : rest; rest = rest.minus(n); return n.gt(0) ? [{ s, n }] : []; });
  return (
    <div className="flex flex-col gap-2 pt-3">
      <div role="status" className="rounded-xl bg-warning-loud px-4 py-3 text-warning-ink">
        <strong className="block text-2xl">{tf("ليهم {amount}", { amount: plain(over.toFixed(2)) })}</strong>
        <span>{tf("دفعوا {paid}، والحساب بقى {total} بعد الإلغاء.", { paid: plain(order.already_paid), total: plain(order.total) })}</span>
      </div>
      {alone && (alone.length ? (
        <div role="radiogroup" aria-label={t("ترجع لمين؟")}>
          <h3 className="pt-1 font-semibold">{t("ترجع لمين؟")}</h3>
          {order.shares.map((s) => {
            const can = alone.includes(s);
            return (
              <label key={s.id} className={cn("flex min-h-14 items-center gap-3 border-b border-border/70 py-1.5", can ? "cursor-pointer" : "text-muted-foreground")}>
                <input type="radio" name={group} className="size-5.5 shrink-0 accent-primary" disabled={!can} checked={who === s.id} onChange={() => onPick(s.id)} />
                <span className="min-w-0 flex-1"><b className="block font-semibold">{words.paid(s)}</b><small className="block text-sm text-muted-foreground">{words.how(s)}</small></span>
                {who === s.id && <span className="font-semibold text-success-ink">{tf("ترجع له {way}", { way: words.ways(s) })}</span>}
              </label>
            );
          })}
        </div>
      ) : (
        <div>
          <h3 className="pt-1 font-semibold">{t("محدش دفع المبلغ ده لوحده، فهيرجع كده:")}</h3>
          <ul>{parts.map(({ s, n }) => <li key={s.id} className="flex min-h-12 items-center justify-between gap-3 border-b border-border/70"><span>{beside(words.nth(s.number), words.ways(s))}</span><b className="num">{plain(n.toFixed(2))}</b></li>)}</ul>
        </div>
      ))}
    </div>
  );
}
