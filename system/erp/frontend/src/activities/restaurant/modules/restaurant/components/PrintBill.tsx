// The bill for the table, before it is paid. Whoever prints it is told they want to pay, so the table shows it.
import { Printer } from "lucide-react";
import { Button } from "@/components/ui";
import { printDocument, receiptParams } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { type Order, ordersApi } from "../ordersApi";

export function PrintBill({ order, onAsked, className }: { order: Order; onAsked: () => void; className?: string }) {
  const { t } = useErpText();
  const print = () => {
    void printDocument(`/restaurant/orders/${order.id}/bill`, receiptParams()).then(onAsked);
    if (order.kind === "table" && order.state !== "bill") ordersApi.askBill(order.id).then(onAsked, () => undefined);
  };
  return <Button type="button" variant="outline" className={className} onClick={print}><Printer className="size-5" aria-hidden />{t("اطبع الحساب")}</Button>;
}
