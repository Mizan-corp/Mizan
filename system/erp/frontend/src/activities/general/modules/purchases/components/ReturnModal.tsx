// Goods sent back to the supplier from what an order's receipts brought in: at the order's own
// cost (and VAT, in proportion), lowering the supplier's balance or refunded into a safe or wallet.
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Skeleton } from "@/components/kit/skeleton";
import { ResponsiveList } from "@/components/app/list";
import { useWriteOnce } from "@app/lib/writeOnce";
import { api } from "@/lib/api";
import { D, money, moneyEGP, qty as fq } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { useAuth } from "@/stores/auth";
import { Button, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { useErpText } from "@app/lib/erpStrings";
import { readAmount } from "@activities/general/modules/inventory/lib";
import Decimal from "decimal.js";
import type { PurchaseRow, Returnable } from "../api";
import { ORDER_WORDS } from "../orderStrings";
import { Foot, FootTotal } from "./Foot";
import { ProductName } from "./ProductName";

export function ReturnModal({ order, onClose }: { order: PurchaseRow | null; onClose: () => void }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf, named, lang } = useErpText(ORDER_WORDS);
  const name = (r: Returnable) => named(r.product_name ?? "", r.product_name_en) || "—";
  const canPay = useAuth((s) => s.can)("finance");
  const [qty, setQty] = useState<Record<string, string>>({});
  const [refund, setRefund] = useState("");
  const [source, setSource] = useState("");
  const [notes, setNotes] = useState("");
  const info = useQuery({
    queryKey: ["purchases", "returns", order?.id],
    queryFn: () => api.get<{ returnable: Returnable[] }>(`/purchases/${order!.id}/returns`),
    enabled: !!order,
  });
  const lines = (info.data?.returnable ?? []).filter((r) => (readAmount(qty[r.product_id]) ?? D(0)).gt(0));
  const bad = (info.data?.returnable ?? []).some((r) => {
    const raw = qty[r.product_id]?.trim();
    if (!raw) return false;
    const q = readAmount(raw);
    return q === null || q.gt(D(r.returnable));
  });
  // What has no price yet goes back first, and nothing is owed for it.
  const priced = (r: Returnable) => Decimal.max(readAmount(qty[r.product_id])!.minus(D(r.waiting ?? 0)), D(0));
  const unitCost = (r: Returnable) => (D(r.waiting ?? 0).gt(0) && D(r.waiting!).gte(D(r.returnable)) ? t("السعر لسه مش معروف") : money(r.unit_cost));
  const unpriced = (r: Returnable) => D(r.waiting ?? 0).gt(0) && D(r.waiting!).lt(D(r.returnable)) && <span className="block text-xs text-muted">{tf("منها {n} من غير سعر، بترجع الأول", { n: fq(r.waiting!) })}</span>;
  const total = lines.reduce((s, r) => s.plus(priced(r).times(D(r.unit_cost).plus(D(r.unit_tax ?? 0)))), D(0));
  const refunding = canPay && (readAmount(refund, 2)?.gt(0) ?? false);
  const badRefund = canPay && !!refund.trim() && !readAmount(refund, 2);
  const needs = [!lines.length && "كمية صنف واحد على الأقل", bad && "الكميات", badRefund && "المسترد نقداً", refunding && !source && "استُلم في"].filter(Boolean) as string[];
  const close = () => { setQty({}); setRefund(""); setSource(""); setNotes(""); send.reset(); onClose(); };

  const send = useWriteOnce({
    mutationFn: (_: void, once) => once.post<{ return_number: string }>(`/purchases/${order!.id}/returns`, {
      items: lines.map((r) => ({ product_id: r.product_id, qty: readAmount(qty[r.product_id])!.toString() })),
      notes: notes.trim() || null,
      ...(refunding ? { refund_amount: readAmount(refund, 2)!.toString(), ...sourceFields(source) } : {}),
    }),
    onSuccess: (r) => {
      toast("success", tf("سُجّل المرتجع {number}", { number: r.return_number }));
      for (const k of ["purchases", "safes", "wallets", "suppliers", "stock"]) qc.invalidateQueries({ queryKey: [k] });
      close();
    },
  });

  const back = (r: Returnable, look: string) => (
    <Input className={`num ${look}`} inputMode="decimal" disabled={D(r.returnable).lte(0)} aria-label={tf("الكمية المرتجعة من {name}", { name: name(r) })}
           value={qty[r.product_id] ?? ""} onChange={(e) => setQty((q) => ({ ...q, [r.product_id]: e.target.value }))} />);

  return (
    <Modal open={!!order} onClose={close} title={`${t(order?.supplier_id ? "مرتجع للمورد" : "مرتجع")} — ${order?.po_number ?? ""}`} wide>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!needs.length && !send.isPending) send.mutate(); }}>
        <p className="text-xs text-muted">
          {t("ترجع البضاعة بتكلفتها في أمر الشراء وتخرج من المخزن، بحد أقصى ما استُلم ولم يُرجع.")}{" "}
          {t(order?.supplier_id ? "تُخصم القيمة من رصيد المورد، أو تدخل الخزنة أو المحفظة إن استرددتها نقداً."
            : "الأمر من غير مورد، فقيمة المرتجع كلها تدخل الخزنة أو المحفظة.")}
        </p>
        {info.isLoading ? <Skeleton className="h-20 w-full" /> : info.isError ? (
          <ErrorBox message={(info.error as Error).message} onRetry={() => info.refetch()} />
        ) : (
          <ResponsiveList tableFrom={600} table={<div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted">
                  <th className="p-2 text-start">{t("الصنف")}</th>
                  <th className="p-2 text-start">{t("المستلم")}</th>
                  <th className="p-2 text-start">{t("المتاح للإرجاع")}</th>
                  <th className="p-2 text-start">{t("تكلفة الوحدة")}</th>
                  <th className="p-2 text-start">{t("الكمية المرتجعة")}</th>
                </tr>
              </thead>
              <tbody>
                {info.data?.returnable.map((r) => (
                  <tr key={r.product_id} className="border-b border-line/60 last:border-0">
                    <td className="p-2 font-semibold"><ProductName name={name(r)} lang={lang(name(r))} /></td>
                    <td className="num p-2 text-xs">{D(r.received).toString()}</td>
                    <td className="num p-2">{D(r.returnable).toString()}</td>
                    <td className="num p-2">{unitCost(r)}{unpriced(r)}</td>
                    <td className="p-2">{back(r, "w-24")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>}>
            <ul role="list" aria-label={t("الأصناف")} className="rounded-xl border border-line">
              {info.data?.returnable.map((r) => (
                <li key={r.product_id} className="flex flex-col gap-2 border-b border-line/60 p-3 last:border-0">
                  <p className="font-semibold wrap-anywhere"><ProductName name={name(r)} lang={lang(name(r))} /></p>
                  <div className="grid grid-cols-2 gap-3 text-[13px] text-muted">
                    <dl className="flex flex-col justify-between gap-1 py-0.5">
                      {([["المستلم", D(r.received).toString()], ["المتاح للإرجاع", D(r.returnable).toString()], ["تكلفة الوحدة", unitCost(r)]] as const).map(([what, value]) => (
                        <div key={what} className="flex flex-wrap items-baseline justify-between gap-x-2"><dt>{t(what)}</dt><dd className="ms-auto text-foreground"><span className="num">{value}</span></dd></div>
                      ))}
                      {unpriced(r)}
                    </dl>
                    <label className="flex min-w-0 flex-col gap-1">{t("الكمية المرتجعة")}{back(r, "h-11 w-full text-foreground")}</label>
                  </div>
                </li>
              ))}
            </ul>
          </ResponsiveList>
        )}
        {bad && <p className="text-xs text-destructive">{t("كمية غير صحيحة أو أكبر من المتاح للإرجاع.")}</p>}
        <div className="flex items-center justify-between text-sm max-sm:hidden">
          <span className="font-semibold text-muted">{t("قيمة المرتجع (تقريبية؛ الرقم النهائي بيتحسب عند الحفظ)")}</span>
          <span className="num font-black">{moneyEGP(total)}</span>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {canPay && (
            <div>
              <label htmlFor="ret-refund" className="mb-1 block text-xs font-semibold text-muted">{t(order?.supplier_id ? "المسترد نقداً من المورد — اختياري" : "المسترد نقداً *")}</label>
              <AmountInput id="ret-refund" className="font-bold" placeholder="0.00" value={refund} onChange={setRefund} />
            </div>
          )}
          {refunding && (
            <div>
              <label htmlFor="ret-source" className="mb-1 block text-xs font-semibold text-muted">{t("استُلم في *")}</label>
              <PaySourceSelect into id="ret-source" className="h-11 sm:h-9" branch={order?.warehouse_id} value={source} onChange={setSource} />
            </div>
          )}
          <div className="sm:col-span-2">
            <label htmlFor="ret-notes" className="mb-1 block text-xs font-semibold text-muted">{t("السبب")}</label>
            <Input id="ret-notes" className="h-11 sm:h-9" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </div>
        <Foot>
          <FootTotal className="sm:hidden" label={t("قيمة المرتجع (تقريبية؛ الرقم النهائي بيتحسب عند الحفظ)")}>{moneyEGP(total)}</FootTotal>
          <StillNeeded items={needs} />
          {send.isError && <ErrorBox message={(send.error as Error).message} />}
          <Button type="submit" className="h-11 w-full font-bold" disabled={needs.length > 0 || send.isPending}>
            {send.isPending ? <Spinner /> : t("تأكيد المرتجع")}
          </Button>
        </Foot>
      </form>
    </Modal>
  );
}
