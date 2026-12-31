// A goods receipt (PUR-4): what arrived now of each line (all that is left by default, 0 for
// nothing), at what unit cost, in which batch and with which expiry; what is paid with it (finance).
// Each receipt is its own document and posts its own ledger entry; the order is partly received
// until every line has arrived.
import { useEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { D, moneyEGP } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { ResponsiveList } from "@/components/app/list";
import { Button, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import Choices from "@app/components/Choices";
import { PaySourceSelect, sourceFields, useOnlySource, useSourceBalance } from "@app/components/PaySourceSelect";
import { useErpText } from "@app/lib/erpStrings";
import { QtyUnit } from "@app/components/QtyUnit";
import { TwoReadings } from "@app/components/TwoReadings";
import { readsTwoWays } from "@app/lib/quantity";
import { useVat } from "@app/lib/vat";
import { useWriteOnce } from "@app/lib/writeOnce";
import { readAmount } from "@activities/general/modules/inventory/lib";
import type { PurchaseDetail } from "../api";
import { asksPrice, priceSays, type ReceiveRow, receiveIssues, receivePayload, receiveRows, receiveTotal } from "../lib";
import { ORDER_WORDS } from "../orderStrings";
import { Foot, FootTotal } from "./Foot";
import { ProductName } from "./ProductName";
import { SupplierField, useSupplierChoice } from "./SupplierField";
import "../receiveStrings";

export function ReceiveModal({ order, onClose }: { order: PurchaseDetail | null; onClose: () => void }) {
  const { t, tf, lang, en, named } = useErpText(ORDER_WORDS);
  const qc = useQueryClient();
  const { toast } = useToast();
  const canPay = useAuth((s) => s.can)("finance");
  const vat = useVat();
  const [rows, setRows] = useState<ReceiveRow[]>([]);
  const [paid, setPaid] = useState("");
  const [chosen, setSource] = useState("");
  const source = useOnlySource(order?.warehouse_id) || chosen;
  const held = useSourceBalance(source, order?.warehouse_id);
  const [notes, setNotes] = useState("");
  const [inclusive, setInclusive] = useState<boolean | null>(null);
  // An order without a supplier: paid in full, or on the account of one chosen here.
  const nobody = !!order && !order.supplier_id;
  const [onAccount, setOnAccount] = useState(false);
  const choice = useSupplierChoice();

  useEffect(() => {
    if (!order) return;
    setRows(receiveRows(order.items.map((i) => ({ ...i, product_name: named(i.product_name, i.product_name_en) }))));
    // A draft's planned payment is made with its first receipt.
    setPaid(order.status === "draft" && Number(order.amount_paid) > 0 ? String(Number(order.amount_paid)) : "");
    setSource("");
    setNotes("");
    setInclusive(order.prices_include_vat);
    setOnAccount(!canPay);
    choice.clear();
    receive.reset();
  }, [order]); // eslint-disable-line react-hooks/exhaustive-deps

  const all = nobody && !onAccount;
  const paying = canPay && (all ? receiveTotal(rows).gt(0) : readAmount(paid, 2)?.gt(0) ?? false);
  const issues = receiveIssues(rows, tf, !all);
  const waits = !all && rows.some(asksPrice);
  if (!all && paid.trim() && readAmount(paid, 2) === null) issues.push(t("المبلغ المدفوع غير صحيح"));
  if (paying && !source) issues.push(t("اختار الفلوس خارجة من أنهي خزنة أو محفظة"));
  if (nobody && !all && !choice.ready) issues.push(t(choice.adding ? "اكتب اسم المورد الجديد" : "اختار المورد"));
  // The server never pays more than the safe or wallet holds.
  const short = paying && held != null && (all ? D(receiveTotal(rows)) : readAmount(paid, 2)!).gt(D(held));
  const set = (i: number, patch: Partial<ReceiveRow>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));
  const qty = (r: ReceiveRow, i: number, width: string) => (
    <Input className={`num ${width}`} inputMode="decimal" aria-label={tf("الكمية المستلمة من {name}", { name: r.product_name })} value={r.qty} onChange={(e) => set(i, { qty: e.target.value })}
           aria-invalid={readsTwoWays(r.qty, r.unit) || undefined} />);
  const readings = (r: ReceiveRow, i: number, look: string) => readsTwoWays(r.qty, r.unit) && <TwoReadings typed={r.qty} unit={r.unit} className={look} onPick={(q) => set(i, { qty: q })} />;
  const cost = (r: ReceiveRow, i: number, width: string) => (
    <Input className={`num aria-invalid:border-warning aria-invalid:bg-warning/10 ${width}`} inputMode="decimal" aria-label={tf("تكلفة {name}", { name: r.product_name })} value={r.unit_cost} onChange={(e) => set(i, { unit_cost: e.target.value })}
           aria-invalid={(all && asksPrice(r)) || undefined} />);
  const free = (r: ReceiveRow) => {
    const says = asksPrice(r) && all ? null : priceSays(r.unit_cost);
    return says && <span className="text-xs text-muted">{t(says)}</span>;
  };
  const batch = (r: ReceiveRow, i: number, width: string) => (
    <Input className={`code ${width}`} dir="ltr" maxLength={64} aria-label={tf("تشغيلة {name}", { name: r.product_name })} value={r.batch_number} onChange={(e) => set(i, { batch_number: e.target.value })} />);
  const expiry = (r: ReceiveRow, i: number, width: string) => (
    <Input type="date" className={width} aria-label={tf("صلاحية {name}", { name: r.product_name })} value={r.expiry_date} onChange={(e) => set(i, { expiry_date: e.target.value })} />);

  const receive = useWriteOnce({
    mutationFn: async (_: void, once) => once.post<{ receipt_number: string; status: string }>(`/purchases/${order!.id}/receive`, {
      items: receivePayload(rows),
      ...(all ? { pay_all: true } : { amount_paid: paying ? readAmount(paid, 2)!.toString() : "0" }),
      ...(nobody && !all ? { supplier_id: await choice.save() } : {}),
      ...(paying ? sourceFields(source) : {}),
      notes: notes.trim() || null,
      ...(vat.data?.vat_registered ? { prices_include_vat: inclusive ?? vat.data.prices_include_vat } : {}),
    }),
    onSuccess: (r) => {
      toast("success", r.status === "partial" ? tf("سُجّل الاستلام {number} — الأمر مستلم جزئياً", { number: r.receipt_number }) : tf("سُجّل الاستلام {number}", { number: r.receipt_number }));
      for (const k of ["purchases", "purchase", "safes", "wallets", "suppliers", "stock", "products"]) qc.invalidateQueries({ queryKey: [k] });
      onClose();
    },
  });

  return (
    <Modal open={!!order} onClose={onClose} title={tf("استلام بضاعة — {number}", { number: order?.po_number ?? "" })} wide>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!issues.length && !short && !receive.isPending) receive.mutate(); }}>
        <p className="text-xs text-muted">
          {t("أدخل ما وصل فعلاً: الكمية (0 لما لم يصل بعد، ويبقى لاستلام لاحق)، وتكلفة الوحدة كما في فاتورة المورد، ورقم التشغيلة والصلاحية عند الحاجة.")}{" "}
          {t(nobody ? "تدخل الكميات المخزن." : "تدخل الكميات المخزن ويُضاف قدرها إلى حساب المورد.")}
        </p>
        <ResponsiveList tableFrom={600} table={
          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted">
                  <th className="p-2 text-start">{t("الصنف")}</th>
                  <th className="p-2 text-start">{t("المتبقي")}</th>
                  <th className="p-2 text-start">{t("المستلم الآن")}</th>
                  <th className="p-2 text-start">{t("تكلفة الوحدة")}</th>
                  <th className="p-2 text-start">{t("التشغيلة")}</th>
                  <th className="p-2 text-start">{t("الصلاحية")}</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r, i) => (
                  <tr key={r.item_id} className="border-b border-line/60 last:border-0">
                    <td className="p-2 font-semibold"><ProductName name={r.product_name} lang={lang(r.product_name)} /></td>
                    <td className="num p-2 text-xs text-muted" lang={lang(r.unit)}><QtyUnit qty={r.remaining} unit={r.unit} /></td>
                    <td className="p-2">{qty(r, i, "w-24")}{readings(r, i, "mt-1.5 w-24 flex-col items-stretch")}</td>
                    <td className="p-2">{cost(r, i, "w-28")}{free(r) && <div className="mt-1 w-28">{free(r)}</div>}</td>
                    <td className="p-2">{batch(r, i, "w-28")}</td>
                    <td className="p-2">{expiry(r, i, "w-40")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        }>
          <ul role="list" aria-label={t("الأصناف")} className="rounded-xl border border-line">
            {rows.map((r, i) => (
              <li key={r.item_id} className="flex flex-col gap-3 border-b border-line/60 p-3 last:border-0">
                <div>
                  <p className="font-semibold"><ProductName name={r.product_name} lang={lang(r.product_name)} /></p>
                  <p className="text-[13px] text-muted">{t("المتبقي")} <span lang={lang(r.unit)}><QtyUnit qty={r.remaining} unit={r.unit} /></span></p>
                </div>
                <div className="grid grid-cols-2 gap-3 text-[13px] text-muted">
                  <label className="flex flex-col gap-1">{t("المستلم الآن")}{qty(r, i, "h-11 w-full text-foreground")}</label>
                  <label className="flex flex-col gap-1">{t("تكلفة الوحدة")}{cost(r, i, "h-11 w-full text-foreground")}{free(r)}</label>
                </div>
                {readings(r, i, "")}
                <details className="text-[13px] text-muted">
                  <summary className="flex min-h-11 cursor-pointer items-center font-medium underline underline-offset-4">{t("التشغيلة والصلاحية")}</summary>
                  <div className="grid grid-cols-2 gap-3 pt-1">
                    <label className="flex min-w-0 flex-col gap-1">{t("التشغيلة")}{batch(r, i, "h-11 w-full text-foreground")}</label>
                    <label className="flex min-w-0 flex-col gap-1">{t("الصلاحية")}{expiry(r, i, "h-11 w-full text-foreground min-w-0")}</label>
                  </div>
                </details>
              </li>
            ))}
          </ul>
        </ResponsiveList>
        <div className="flex items-center justify-between text-sm max-sm:hidden">
          <span className="font-semibold text-muted">{t(vat.data?.vat_registered ? "قيمة هذا الاستلام (قبل حساب الضريبة)" : "قيمة هذا الاستلام")}</span>
          <span className="num text-lg font-black">{moneyEGP(receiveTotal(rows))}</span>
        </div>
        {waits && <p className="text-[13px] text-muted">{t("اللي سعره لسه مش معروف هيدخل المخزن بتكلفة الصنف الحالية، وقيمته مش هتتسجل على المورد غير لما تكتب سعره من صفحة الأمر.")}</p>}
        {vat.data?.vat_registered && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={inclusive ?? vat.data.prices_include_vat} onChange={(e) => setInclusive(e.target.checked)} />
            {t("التكلفة شاملة ضريبة القيمة المضافة (تُسجَّل ضريبة مدخلات، والمخزون بالتكلفة قبل الضريبة)")}
          </label>
        )}
        {nobody && (
          <div className="flex flex-col gap-1.5">
            <span id="rc-how" className="text-xs font-semibold text-muted">{t("اتدفع تمنها إزاي؟")}</span>
            <Choices labelledBy="rc-how" picked={onAccount ? "account" : "all"} onPick={(id) => id && setOnAccount(id === "account")}
                     options={[{ id: "all", name: t("اتدفعت كلها"), disabled: !canPay }, { id: "account", name: t("على حساب مورد") }]} />
            {!canPay && <p className="text-[13px] text-muted">{t("«اتدفعت كلها» بيختارها اللي معاه صلاحية المالية، لأن الفلوس بتخرج من خزنة. اختار المورد، والقيمة تتسجل على حسابه.")}</p>}
          </div>
        )}
        {nobody && onAccount && <SupplierField choice={choice} />}
        <div className="grid gap-3 sm:grid-cols-2">
          {canPay && !all && (
            <div>
              <label htmlFor="rc-paid" className="mb-1 block text-xs font-semibold text-muted">{t("المدفوع الآن (ج.م)")}</label>
              <Input id="rc-paid" className="num h-11 font-bold sm:h-9" inputMode="decimal" placeholder="0.00" value={paid} onChange={(e) => setPaid(e.target.value)} />
            </div>
          )}
          {paying && (
            <div>
              <label htmlFor="rc-source" className="mb-1 block text-xs font-semibold text-muted">{t("دُفع من *")}</label>
              <PaySourceSelect id="rc-source" branch={order?.warehouse_id} className="h-11 sm:h-9" value={source} onChange={setSource} />
              {short && <p id="rc-short" role="alert" className="mt-1 text-[13px] font-medium text-destructive-ink">{all ? tf("فيها {held} بس، والبضاعة بـ {total}. اختار مكان تاني، أو سجّلها على حساب مورد.", { held: moneyEGP(held!), total: moneyEGP(receiveTotal(rows)) })
                : tf("فيها {held} بس. قلّل المدفوع أو اختار مكان تاني، والباقي يفضل على حساب المورد.", { held: moneyEGP(held) })}</p>}
              {all && !short && <p className="mt-1 text-[13px] text-muted">{t(vat.data?.vat_registered ? "تمن البضاعة كله وضريبتها هيخرجوا من المكان ده." : "تمن البضاعة كله هيخرج من المكان ده.")}</p>}
            </div>
          )}
          <div className="sm:col-span-2">
            <label htmlFor="rc-notes" className="mb-1 block text-xs font-semibold text-muted">{t("ملاحظات (رقم فاتورة المورد مثلاً)")}</label>
            <Input id="rc-notes" className="h-11 sm:h-9" maxLength={1000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </div>
        {!canPay && !nobody && <p className="text-[11px] text-muted">{t("الدفع للمورد يسجله من يملك صلاحية المالية؛ يُضاف كامل قيمة الاستلام إلى رصيد المورد.")}</p>}
        <Foot>
          <FootTotal className="sm:hidden" label={t(vat.data?.vat_registered ? "قيمة هذا الاستلام (قبل حساب الضريبة)" : "قيمة هذا الاستلام")}>{moneyEGP(receiveTotal(rows))}</FootTotal>
          {issues.length > 0 && <p id="rc-missing" className="text-[13px] font-medium text-foreground max-sm:line-clamp-2">{issues.join(en ? ", " : "، ")}</p>}
          {receive.isError && <ErrorBox message={(receive.error as Error).message} />}
          <Button type="submit" className="h-11 w-full font-bold" aria-describedby={[issues.length && "rc-missing", short && "rc-short"].filter(Boolean).join(" ") || undefined} disabled={!!issues.length || short || receive.isPending}>
            {receive.isPending ? <Spinner /> : t("تأكيد الاستلام")}
          </Button>
        </Foot>
      </form>
    </Modal>
  );
}
