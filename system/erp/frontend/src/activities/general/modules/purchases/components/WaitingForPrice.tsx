// What still waits for a price: how many deliveries, what their goods are counted at until then, and the way to each.
import { useQuery } from "@tanstack/react-query";
import { ChevronDown } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { date, moneyEGP } from "@/lib/format";
import { deliveries } from "@app/lib/deliveries";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import "../orderStrings";
import type { WaitingReceipts } from "../api";
import { productsInWords } from "../lib";

export function WaitingForPrice() {
  const { t, tf } = useErpText();
  const { tenantTo } = useTenantNav();
  const waits = useQuery({ queryKey: ["purchases", "waiting"], queryFn: () => api.get<WaitingReceipts>("/purchases/waiting-for-price") }).data;
  if (!waits?.receipts) return null;
  return (
    <details open={waits.receipts <= 3} className="group rounded-xl border border-warning/40 bg-warning/10 text-sm">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 p-3 [&::-webkit-details-marker]:hidden">
        <span>{t("بضاعة سعرها لسه مش معروف:")} <b>{deliveries(waits.receipts, { t, tf })}</b>{" "}
          {tf("محسوبة بـ {worth} لحد ما السعر يتكتب.", { worth: moneyEGP(waits.worth) })}</span>
        <ChevronDown className="size-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <ul role="list" className="border-t border-warning/30">
        {waits.items.map((r) => (
          <li key={r.receipt_id} className="border-b border-warning/20 last:border-0">
            <Link to={tenantTo(`/purchases/${r.purchase_id}`)} className="flex min-h-11 items-center justify-between gap-3 px-3 py-2 hover:bg-warning/10">
              <span className="flex min-w-0 flex-col">
                <span><span className="num font-bold underline underline-offset-4" dir="ltr">{r.po_number}</span> <bdi>{r.supplier_name}</bdi></span>
                <span className="text-xs text-muted">{date(r.created_at)} · {productsInWords(r.products, tf)}{r.warehouse_name && <> · <bdi>{r.warehouse_name}</bdi></>}</span>
              </span>
              <span className="num shrink-0 font-bold">{moneyEGP(r.worth)}</span>
            </Link>
          </li>
        ))}
      </ul>
    </details>
  );
}
