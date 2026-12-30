// The one thing to do with an order that has nothing new on it: say the food reached them, then that they want the bill.
import { useMutation } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import { type Order, ordersApi } from "../ordersApi";
import { filled, mainButton, useOrderWords } from "./orderParts";

export function NextStep({ order, onDone }: { order: Order; onDone: (said: string) => void }) {
  const { t, tf } = useErpText();
  const { title } = useOrderWords();
  const { toast } = useToast();
  const name = title(order);
  const onError = (e: Error) => toast("error", e.message);
  const carry = useMutation({ mutationFn: () => ordersApi.handOver(order.id), onError,
    onSuccess: () => onDone(tf(order.kind === "table" ? "{name}: الأكل وصلهم" : "{name}: اتسلّم", { name })) });
  const bill = useMutation({ mutationFn: () => ordersApi.askBill(order.id), onError, onSuccess: () => onDone(tf("{name}: عايزين الحساب", { name })) });
  const note = "rounded-xl p-4 text-center font-semibold";
  if (order.to_carry) {
    return <button type="button" className={cn(mainButton, filled)} disabled={carry.isPending} onClick={() => carry.mutate()}>{order.kind === "table" ? t("الأكل وصلهم") : t("اتسلّم")}</button>;
  }
  if (order.state === "bill") return <p className={cn(note, "bg-warning-loud text-warning-ink")}>{t("طلبوا الحساب.")}</p>;
  if (order.kind !== "table") return <p className={cn(note, "bg-secondary")}>{order.state === "made" ? t("اتسلّم، ولسه ما اتدفعش.") : t("بيتجهز في المطبخ.")}</p>;
  return (
    <button type="button" className={cn(mainButton, "border-2 border-primary bg-card text-primary hover:bg-primary/6")} disabled={bill.isPending} onClick={() => bill.mutate()}>{t("عايزين الحساب")}</button>
  );
}
