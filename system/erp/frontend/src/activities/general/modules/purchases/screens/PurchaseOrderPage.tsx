// One purchase order (PUR-4): its lines (ordered, received, left), its goods receipts with what each
// brought (cost, batch, expiry), the movements it made on the supplier's account (invoices, payments
// with a receipt) and its returns. A draft is edited, cancelled, deleted or received; a partly
// received order receives the rest or is closed; received goods can go back to the supplier.
import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, Ban, Barcode, CheckCheck, FileUp, PackageCheck, Pencil, Printer, Trash2, Undo2 } from "lucide-react";
import { ResponsiveList } from "@/components/app/list";
import { Skeleton } from "@/components/kit/skeleton";
import { api, apiUrl } from "@/lib/api";
import { D, date as fmtDate, dateTime, money, moneyEGP, qty as fq, signedMoney } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Badge, Button, ConfirmDialog, Empty, ErrorBox, useToast } from "@/components/ui";
import { QtyUnit } from "@app/components/QtyUnit";
import { printDocument, receiptParams } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { imageSrc } from "@activities/general/modules/inventory/lib";
import { LabelsDialog } from "@activities/general/modules/inventory/components/LabelsDialog";
import type { PurchaseDetail } from "../api";
import { ChooseSupplierModal } from "../components/ChooseSupplierModal";
import { OrderForm } from "../components/OrderForm";
import { PriceModal } from "../components/PriceModal";
import { PurchasesHeader } from "../components/PurchasesHeader";
import { ReceiveModal } from "../components/ReceiveModal";
import { ReturnModal } from "../components/ReturnModal";
import { actionsFor, movementNote, productsInWords, receivedLabels, STATUS } from "../lib";
import { ORDER_WORDS } from "../orderStrings";
import { ProductName } from "../components/ProductName";

type Confirm = "cancel" | "delete" | "close" | null;

export default function PurchaseOrderPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const { toast } = useToast();
  const { t, tf, named, lang } = useErpText(ORDER_WORDS);
  const canBuy = useAuth((s) => s.can)("purchases");
  const [editing, setEditing] = useState(false);
  const [receiving, setReceiving] = useState(false);
  const [returning, setReturning] = useState(false);
  const [choosing, setChoosing] = useState(false);
  const [pricing, setPricing] = useState(false);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [labels, setLabels] = useState<{ id: string; copies: number }[] | null>(null);
  const invoiceInput = useRef<HTMLInputElement>(null);
  const [deleted, setDeleted] = useState(false);
  const order = useQuery({ queryKey: ["purchases", "detail", id], queryFn: () => api.get<PurchaseDetail>(`/purchases/${id}`), enabled: !deleted });
  const po = order.data;

  const act = useMutation({
    mutationFn: (what: Exclude<Confirm, null>) =>
      what === "delete" ? api.del(`/purchases/${id}`) : api.post(`/purchases/${id}/${what}`, {}),
    onSuccess: (_r, what) => {
      toast("success", t(what === "delete" ? "حُذفت المسودة" : what === "cancel" ? "أُلغي أمر الشراء" : "أُغلق أمر الشراء"));
      setConfirm(null);
      if (what === "delete") {
        setDeleted(true);
        qc.invalidateQueries({ queryKey: ["purchases", "list"] });
        navigate(tenantTo("/purchases"));
        return;
      }
      qc.invalidateQueries({ queryKey: ["purchases"] });
    },
    onError: (e) => { setConfirm(null); toast("error", (e as Error).message); },
  });

  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.append("file", file);
      return api.postForm(`/purchases/${id}/upload-invoice`, form);
    },
    onSuccess: () => { toast("success", t("رُفعت فاتورة المورد")); qc.invalidateQueries({ queryKey: ["purchases", "detail", id] }); },
    onError: (e) => toast("error", (e as Error).message),
  });

  const [clearing, setClearing] = useState(false);
  const clear = useMutation({
    mutationFn: () => api.del(`/purchases/${id}/invoice-image`),
    onSuccess: () => { toast("success", t("اتمسحت الصورة")); qc.invalidateQueries({ queryKey: ["purchases", "detail", id] }); },
    onError: (e) => toast("error", (e as Error).message),
    onSettled: () => setClearing(false),
  });

  if (order.isLoading) return <div className="flex flex-col gap-3"><Skeleton className="h-16 w-full" /><Skeleton className="h-64 w-full" /></div>;
  if (order.isError || !po) {
    return (
      <div className="flex flex-col gap-4">
        <Link to={tenantTo("/purchases")} className="inline-flex items-center gap-1 text-sm text-primary"><ArrowRight className="size-4 ltr:rotate-180" /> {t("أوامر الشراء")}</Link>
        <ErrorBox message={(order.error as Error)?.message ?? t("أمر الشراء غير موجود")} onRetry={() => order.refetch()} />
      </div>
    );
  }
  const can = actionsFor(po.status);
  // A label for each piece that came: of one receipt, or of an order received before receipts were kept.
  const labelsButton = (items: { id: string; copies: number }[]) => (
    <Button variant="outline" size="sm" onClick={() => setLabels(items)}><Barcode className="size-4" /> {t("ملصقات الباركود")}</Button>
  );
  const olderLabels = receivedLabels(po.items.map((i) => ({ product_id: i.product_id, qty: i.qty_received })));
  const waiting = po.waiting ?? [];
  // «السعر لسه مش معروف» is said once, where the price will be.
  const price = (cost: string | null) => (cost === null ? <span className="text-warning-ink">{t("السعر لسه مش معروف")}</span> : D(cost).isZero() ? t("ببلاش") : money(cost));
  const left = po.items.reduce((s, i) => s.plus(D(i.qty_remaining)), D(0));

  return (
    <div className="flex flex-col gap-6">
      <Link to={tenantTo("/purchases")} className="inline-flex items-center gap-1 self-start text-xs font-semibold text-primary">
        <ArrowRight className="size-4 ltr:rotate-180" /> {t("أوامر الشراء")}
      </Link>
      <PurchasesHeader
        title={<span className="flex items-center gap-3"><span className="num" dir="ltr">{po.po_number}</span><Badge tone={STATUS[po.status].tone}>{t(STATUS[po.status].label)}</Badge></span>}
        subtitle={`${po.supplier_name ?? t("شراء نقدي")} · ${po.warehouse_name ?? ""} · ${tf("أنشأه {who} في {day}", { who: po.created_by_name ?? "—", day: fmtDate(po.created_at) })}`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={() => printDocument(`/purchases/${po.id}/document`, receiptParams())}>
              <Printer className="size-4" /> {t("طباعة الأمر")}
            </Button>
            {canBuy && can.edit && <Button variant="outline" size="sm" onClick={() => setEditing(true)}><Pencil className="size-4" /> {t("تعديل")}</Button>}
            {canBuy && can.receive && <Button size="sm" onClick={() => setReceiving(true)}><PackageCheck className="size-4" /> {t(po.status === "partial" ? "استلام الباقي" : "استلام")}</Button>}
            {canBuy && can.returnGoods && <Button variant="outline" size="sm" onClick={() => setReturning(true)}><Undo2 className="size-4" /> {t(po.supplier_id ? "مرتجع للمورد" : "مرتجع")}</Button>}
            {canBuy && can.close && <Button variant="ghost" size="sm" onClick={() => setConfirm("close")}><CheckCheck className="size-4" /> {t("إغلاق دون الباقي")}</Button>}
            {canBuy && can.cancel && <Button variant="ghost" size="sm" onClick={() => setConfirm("cancel")}><Ban className="size-4" /> {t("إلغاء")}</Button>}
            {canBuy && can.remove && <Button variant="ghost" size="sm" onClick={() => setConfirm("delete")}><Trash2 className="size-4 text-destructive" /> {t("حذف")}</Button>}
          </>
        }
      />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label={t("إجمالي الأمر")} value={moneyEGP(po.ordered_total)} hint={t("الكميات المطلوبة بتكلفة الأمر")} />
        <Stat label={t("قيمة المستلم")} value={po.status === "draft" || po.status === "cancelled" ? "—" : moneyEGP(po.total)}
              hint={D(po.tax_amount ?? 0).gt(0) ? tf("منها ضريبة {amount}", { amount: moneyEGP(po.tax_amount!) }) : po.supplier_id ? t("يُضاف إلى حساب المورد") : undefined} />
        <Stat label={t("المدفوع عند الاستلام")} value={moneyEGP(po.status === "draft" ? 0 : po.amount_paid ?? 0)} hint={po.status === "draft" && D(po.amount_paid ?? 0).gt(0) ? tf("مخطط: {amount}", { amount: moneyEGP(po.amount_paid) }) : ""} />
        <Stat label={t("المتبقي للاستلام")} value={po.status === "cancelled" ? "—" : `${fq(left)}`} hint={t(po.status === "received" && left.gt(0) ? "أُغلق دون استلامه" : "وحدة من كل الأصناف")} />
      </div>
      {D(po.owed_to_nobody).gt(0) && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
          <p>{tf("باقي {amount} من الأمر ده مش على حساب حد، عشان اتستلم من غير مورد.", { amount: moneyEGP(po.owed_to_nobody) })}</p>
          {canBuy && <Button size="sm" className="h-11 sm:h-9" onClick={() => setChoosing(true)}>{t("اختار المورد")}</Button>}
        </div>
      )}
      {waiting.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-warning/40 bg-warning/10 p-3 text-sm">
          <p>{t("بضاعة سعرها لسه مش معروف:")} <b>{productsInWords(waiting.length, tf)}</b>{" "}
            {tf("محسوبة بـ {worth} لحد ما السعر يتكتب.", { worth: moneyEGP(waiting.reduce((s, l) => s.plus(D(l.qty).times(D(l.held_cost))), D(0))) })}{" "}
            {t("المورد لسه مش متسجل له حاجة عليها.")}</p>
          {canBuy && <Button size="sm" className="h-11 sm:h-9" onClick={() => setPricing(true)}>{t("اكتب السعر")}</Button>}
        </div>
      )}
      {po.notes && <p className="rounded-xl border border-line bg-card p-3 text-sm text-muted">{po.notes}</p>}
      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-card p-3 text-sm">
        <span className="font-semibold">{t("فاتورة المورد:")}</span>
        {po.invoice_image_url
          ? <a href={imageSrc(po.invoice_image_url, apiUrl) ?? "#"} target="_blank" rel="noreferrer" className="text-primary underline">{t("عرض الملف المرفوع")}</a>
          : <span className="text-muted">{t("لم تُرفع بعد")}</span>}
        <input ref={invoiceInput} type="file" accept="image/jpeg,image/png,image/gif,image/webp,application/pdf" className="hidden"
               onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); e.target.value = ""; }} />
        {canBuy && (
          <Button variant="outline" size="sm" disabled={upload.isPending} onClick={() => invoiceInput.current?.click()}>
            <FileUp className="size-4" /> {t(po.invoice_image_url ? "استبدال" : "رفع صورة أو PDF")}
          </Button>
        )}
        {canBuy && po.invoice_image_url && (
          <Button variant="outline" size="sm" disabled={clear.isPending} onClick={() => setClearing(true)}>
            <Trash2 className="size-4" /> {t("امسح الصورة")}
          </Button>
        )}
      </div>

      <section className="flex flex-col gap-3">
        <h2 className="text-base font-bold">{t("الأصناف")}</h2>
        <ResponsiveList tableFrom={600} table={<div className="overflow-x-auto rounded-xl border border-line bg-card">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-muted">
                <th className="p-3 text-start">{t("الصنف")}</th>
                <th className="p-3 text-end">{t("المطلوب")}</th>
                <th className="p-3 text-end">{t("المستلم")}</th>
                <th className="p-3 text-end">{t("المتبقي")}</th>
                <th className="p-3 text-end">{t("تكلفة الوحدة")}</th>
              </tr>
            </thead>
            <tbody>
              {po.items.map((i) => (
                <tr key={i.id} className="border-b border-line/60 last:border-0">
                  <td className="p-3 font-semibold"><ProductName name={named(i.product_name, i.product_name_en)} lang={lang(named(i.product_name, i.product_name_en))} /></td>
                  <td className="num p-3 text-end"><QtyUnit qty={fq(i.qty_ordered)} unit={i.unit} unitClass="text-xs text-muted" /></td>
                  <td className="num p-3 text-end">{fq(i.qty_received)}</td>
                  <td className={`num p-3 text-end ${D(i.qty_remaining).gt(0) ? "font-bold text-warning" : "text-muted"}`}>{fq(i.qty_remaining)}</td>
                  <td className="num p-3 text-end">{price(i.unit_cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>}>
          <ul role="list" aria-label={t("الأصناف")} className="rounded-xl border border-line bg-card">
            {po.items.map((i) => (
              <li key={i.id} className="flex flex-col gap-2 border-b border-line/60 p-3 text-sm last:border-0">
                <p className="font-semibold wrap-anywhere"><ProductName name={named(i.product_name, i.product_name_en)} lang={lang(named(i.product_name, i.product_name_en))} /></p>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-1 text-[13px] text-muted">
                  {([["المطلوب", <QtyUnit qty={fq(i.qty_ordered)} unit={i.unit} />], ["تكلفة الوحدة", price(i.unit_cost)], ["المستلم", fq(i.qty_received)], ["المتبقي", fq(i.qty_remaining)]] as const).map(([what, value]) => (
                    <div key={what} className="flex flex-wrap items-baseline justify-between gap-x-2">
                      <dt>{t(what)}</dt>
                      <dd className={`num ms-auto ${what === "المتبقي" && D(i.qty_remaining).gt(0) ? "font-bold text-warning" : "text-foreground"}`}>{value}</dd>
                    </div>
                  ))}
                </dl>
              </li>
            ))}
          </ul>
        </ResponsiveList>
      </section>

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-base font-bold">{t("إذونات الاستلام")}</h2>
          {canBuy && !po.receipts.length && olderLabels.length > 0 && labelsButton(olderLabels)}
        </div>
        {!po.receipts.length ? (
          <Empty text={t(po.status === "received" ? "استُلم هذا الأمر قبل تسجيل الإذونات منفصلة" : "لم يُستلم شيء بعد")}
                 hint={po.status === "received" ? t("الكميات المستلمة في جدول الأصناف أعلاه.") : undefined} />
        ) : (
          <div className="flex flex-col gap-3">
            {po.receipts.map((r) => (
              <div key={r.id} className="rounded-xl border border-line bg-card">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line/60 px-4 py-2 text-sm">
                  <span className="flex items-center gap-2"><span className="num font-bold" dir="ltr">{r.receipt_number}</span><span className="text-xs text-muted">{dateTime(r.created_at)} · {r.created_by_name ?? ""}</span></span>
                  <span className="flex items-center gap-3 text-xs">
                    <span>{t("القيمة")} <span className="num font-bold">{moneyEGP(r.total)}</span></span>
                    {D(r.amount_paid).gt(0) && <span>{t("مدفوع")} <span className="num font-bold">{moneyEGP(r.amount_paid)}</span> {tf("من {safe}", { safe: r.safe_name ?? r.wallet_name ?? "" })}</span>}
                    {r.prices_only ? <span className="text-muted">{t("سعر بضاعة استُلمت قبله")}</span> : canBuy && labelsButton(receivedLabels(r.items))}
                  </span>
                </div>
                <table className="w-full text-xs">
                  <tbody>
                    {r.items.map((it) => (
                      <tr key={it.id} className="border-b border-line/40 last:border-0">
                        <td className="px-4 py-2"><ProductName name={named(it.product_name, it.product_name_en)} lang={lang(named(it.product_name, it.product_name_en))} /></td>
                        <td className="num px-4 py-2 text-end">{fq(it.qty)} × {price(it.unit_cost)}
                          {D(it.unit_cost ?? 0).gt(0) && it.net_amount !== null && D(it.net_amount).isZero() && <span className="block text-xs text-muted">{t("سعرها اتكتب بعد الاستلام")}</span>}</td>
                        <td className="px-4 py-2 text-muted">{it.batch_number ? <>{t("تشغيلة")} <span className="code" dir="ltr">{it.batch_number}</span></> : ""}{it.expiry_date ? ` · ${tf("صلاحية {day}", { day: fmtDate(it.expiry_date) })}` : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {r.notes && <p className="px-4 py-2 text-xs text-muted">{r.notes}</p>}
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        {po.supplier_id && <section className="flex min-w-0 flex-col gap-3">
          <h2 className="text-base font-bold">{t("حساب المورد من هذا الأمر")}</h2>
          {!po.payments.length ? <Empty text={t("لا حركات بعد")} hint={t("تُسجَّل قيمة كل استلام وما دُفع معه، ومرتجعاته.")} /> : (
            <ul className="divide-y divide-line/60 rounded-xl border border-line bg-card text-sm">
              {po.payments.map((m) => (
                <li key={m.id} className="flex items-center justify-between gap-2 px-3 py-2">
                  <span className="min-w-0">
                    <span className="block wrap-anywhere"><ProductName name={movementNote(m, tf)} /></span>
                    <span className="text-[11px] text-muted">{dateTime(m.created_at)}{m.safe_name || m.wallet_name ? ` · ${m.safe_name ?? m.wallet_name}` : ""}</span>
                  </span>
                  <span className={`num shrink-0 font-bold ${m.type === "debit" ? "text-destructive" : "text-success"}`}>
                    {signedMoney(m.type === "debit" ? "+" : "−", m.amount)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>}
        <section className="flex min-w-0 flex-col gap-3">
          <h2 className="text-base font-bold">{t(po.supplier_id ? "المرتجعات للمورد" : "المرتجعات")}</h2>
          {!po.returns.length ? <Empty text={t("لا مرتجعات")} /> : (
            <ul className="divide-y divide-line/60 rounded-xl border border-line bg-card text-sm">
              {po.returns.map((r) => (
                <li key={r.id} className="flex items-center justify-between gap-2 px-3 py-2">
                  <span><span className="num font-bold" dir="ltr">{r.return_number}</span> <span className="text-[11px] text-muted">{dateTime(r.created_at)}</span></span>
                  <span className="text-xs">
                    <span className="num font-bold">{moneyEGP(r.total)}</span>
                    {D(r.refund_amount).gt(0) && <span className="text-muted"> · {tf("مسترد {amount}", { amount: moneyEGP(r.refund_amount) })}</span>}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <OrderForm open={editing} order={po} onClose={() => setEditing(false)} />
      <ReceiveModal order={receiving ? po : null} onClose={() => setReceiving(false)} />
      <ReturnModal order={returning ? po : null} onClose={() => setReturning(false)} />
      <PriceModal order={pricing ? po : null} onClose={() => setPricing(false)} />
      {choosing && <ChooseSupplierModal order={po} onClose={() => setChoosing(false)} />}
      <ConfirmDialog
        open={!!confirm}
        onClose={() => setConfirm(null)}
        onConfirm={() => confirm && act.mutate(confirm)}
        title={t(confirm === "delete" ? "حذف المسودة" : confirm === "cancel" ? "إلغاء أمر الشراء" : "إغلاق أمر الشراء")}
        message={t(confirm === "delete" ? "تُحذف المسودة نهائياً؛ لم يُستلم بها شيء ولم يُدفع."
          : confirm === "cancel" ? "يبقى الأمر في السجل ملغياً ولا يمكن استلامه."
          : "يصبح الأمر مستلماً بما وصل فقط؛ لا يُستلم الباقي بعد ذلك (سجّل أمراً جديداً إن وصل). لا يُرحَّل شيء جديد.")}
        confirmLabel={t(confirm === "delete" ? "حذف" : confirm === "cancel" ? "إلغاء الأمر" : "إغلاق")}
        backLabel={confirm === "cancel" ? t("رجوع") : undefined}
      />
      <ConfirmDialog
        open={clearing}
        onClose={() => setClearing(false)}
        onConfirm={() => clear.mutate()}
        title={t("تمسح صورة فاتورة المورد؟")}
        message={t("الصورة هتتمسح ومش هترجع. أمر الشراء وحساب المورد زي ما هما.")}
        confirmLabel={t("امسح الصورة")}
      />
      <LabelsDialog items={labels} onClose={() => setLabels(null)} />
    </div>
  );
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-xl border border-line bg-card p-4">
      <p className="text-[11px] font-medium text-muted">{label}</p>
      <p className="num mt-1 text-lg font-bold">{value}</p>
      {hint && <p className="mt-0.5 text-[10px] text-muted">{hint}</p>}
    </div>
  );
}
