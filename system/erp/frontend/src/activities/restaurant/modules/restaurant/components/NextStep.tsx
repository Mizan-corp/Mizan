// The one thing to do with an order that has nothing new on it: say the food reached them, then the bill. Whoever takes the
// money pays from here; a waiter says they want to.
import { useMutation } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { type Order, ordersApi } from "../ordersApi";
import { leftOf } from "../split";
import { filled, mainButton, outlined, plain, useOrderWords } from "./orderParts";
import { PayButton, pressOf } from "./Pay";

export const useMayPay = () => useAuth((s) => s.can("pos"));

/** `split`: one person at a time, or going on with that. */
export function NextStep({ order, onDone, onPay }: { order: Order; onDone: (said: string) => void; onPay: (split: boolean) => void }) {
  const { t, tf } = useErpText();
  const { title } = useOrderWords();
  const { toast } = useToast();
  const pays = useMayPay() && !order.paid;
  const name = title(order), table = order.kind === "table";
  const onError = (e: Error) => toast("error", e.message);
  const carry = useMutation({ mutationFn: () => ordersApi.handOver(order.id), onError,
    onSuccess: () => onDone(tf(table ? "{name}: الأكل وصلهم" : "{name}: اتسلّم", { name })) });
  const bill = useMutation({ mutationFn: () => ordersApi.askBill(order.id), onError, onSuccess: () => onDone(tf("{name}: عايزين الحساب", { name })) });
  const close = useMutation({ mutationFn: () => ordersApi.pay(order.id, { request_id: pressOf(order.id), total: order.total, paid: order.already_paid, payments: [], customer_id: null }), onError,
    onSuccess: () => onDone(tf("{name}: الحساب اتقفل", { name })) });
  const shared = order.shares.length > 0, asked = order.state === "bill";
  // A table that asked for its bill has eaten, and someone at the counter pays first: the money is the main thing then.
  const moneyFirst = pays && (!table || asked || shared);
  const carried = order.to_carry && !(moneyFirst && table && asked) && (
    <button type="button" className={cn(mainButton, moneyFirst ? outlined : filled, moneyFirst && "min-h-12 text-base lg:min-h-12 lg:text-base")} disabled={carry.isPending} onClick={() => carry.mutate()}>{table ? t("الأكل وصلهم") : t("اتسلّم")}</button>
  );
  if (pays && (moneyFirst || !order.to_carry)) return <div className="flex flex-col gap-2">{carried}
    {shared ? D(order.total).eq(order.already_paid) ? <button type="button" className={cn(mainButton, filled)} disabled={close.isPending} onClick={() => close.mutate()}>{t("اقفل الحساب")}</button>
      : <button type="button" className={cn(mainButton, filled, "flex-col gap-0")} disabled={order.discount?.over} onClick={() => onPay(true)}>{t("كمّل الدفع")}<small className="text-[15px] font-medium">{tf("باقي {left}", { left: plain(leftOf(order).toFixed(2)) })}</small></button>
      : <div className="flex gap-2"><PayButton total={order.total} disabled={order.discount?.over} onClick={() => onPay(false)} />
        {table && <button type="button" className={cn(mainButton, outlined, "w-auto shrink-0 px-4 text-base lg:text-base")} disabled={order.discount?.over} onClick={() => onPay(true)}>{t("قسّم الحساب")}</button>}</div>}</div>;
  if (carried) return carried;
  const note = "rounded-xl p-4 text-center font-semibold";
  if (order.paid) return <p className={cn(note, "bg-secondary")}>{t("اتدفع، ولسه بيتجهز في المطبخ.")}</p>;
  if (order.state === "bill") return <p className={cn(note, "bg-warning-loud text-warning-ink")}>{t("طلبوا الحساب.")}</p>;
  if (!table) return <p className={cn(note, "bg-secondary")}>{order.state === "made" ? t("اتسلّم، ولسه ما اتدفعش.") : t("بيتجهز في المطبخ.")}</p>;
  return <button type="button" className={cn(mainButton, outlined)} disabled={bill.isPending} onClick={() => bill.mutate()}>{t("عايزين الحساب")}</button>;
}
