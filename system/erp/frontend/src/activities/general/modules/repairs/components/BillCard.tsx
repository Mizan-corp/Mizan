import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Plus, Printer } from "lucide-react";
import { RowMenu } from "@/components/app/list";
import { Button } from "@/components/kit/button";
import { DropdownMenuGroup, DropdownMenuItem } from "@/components/kit/dropdown-menu";
import { useAuth } from "@/stores/auth";
import { writeWhen, type Stage } from "@app/framework/stages";
import { printDocument } from "@app/lib/documents";
import { useTenantNav } from "@app/lib/tenant";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { BilledResult, RepairsClient, Ticket, TicketBill, TicketPart, TicketPrice } from "../api";
import { forInspection, handOver, heldOf, isClosed, said, takeWord, type Step, TOUCH, TOUCH_LINK } from "../ticketView";
import DepositDialog, { type DepositWindow, Held } from "./Deposits";
import InvoiceDialog, { type InvoiceKind } from "./InvoiceDialog";
import { AddPartDialog, LowerPriceDialog } from "./PartDialogs";
import { useWritesBefore } from "./PaidBefore";
import { PAID_BY } from "./Pay";
import { PriceDialog } from "./TicketPriceCard";

/** The parts on the ticket, what was paid before its invoice, and the invoice, which is the price the customer approved: the
 * parts, and the rest is labour. Turned off, it only finishes what is already on the ticket. */
export default function BillCard({ ticket, prices, bill, stages, next, api, onBill, onBilled, onPriced }: {
  ticket: Ticket; prices: TicketPrice[]; bill: TicketBill; stages: Stage[]; next: Step | null; api: RepairsClient;
  onBill: (bill: TicketBill) => void; onBilled: (done: BilledResult) => void; onPriced: () => void;
}) {
  const can = useAuth((s) => s.can);
  const lang = useUILang();
  const { tenantTo } = useTenantNav();
  const [adding, setAdding] = useState(false);
  const [lowering, setLowering] = useState<TicketPart | null>(null);
  const [pricing, setPricing] = useState(false);
  const [billing, setBilling] = useState<InvoiceKind | null>(null);
  const [deposit, setDeposit] = useState<DepositWindow | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [note, setNote] = useState<{ text: string; print?: string }>({ text: "" });
  const money = (amount: string) => <bdi>{moneyText(amount, lang, ticket.price?.currency)}</bdi>;
  const manage = can("repairs:manage");
  const change = manage && bill.can_change;
  const adds = change && bill.adds;
  const takes = manage && can("repairs:bill");
  const { parts, invoice } = bill;
  const held = Number(heldOf(bill).total) > 0;
  const takesNow = takes && !!bill.takes_deposit;
  const writesBefore = useWritesBefore();
  // Before anyone knows whether a repair follows it, an inspection's money is taken and its invoice waits for the end: made
  // now, it would hold the repair's price.
  const waitsForEnd = forInspection(ticket.price) && bill.adds && !isClosed(ticket, stages) && !handOver(ticket, stages, prices)?.next;
  // `?invoice`: they were handing the device over without one, and chose to make it; `=inspection`: they were cancelling.
  const [address, setAddress] = useSearchParams();
  const asked = address.get("invoice");
  useEffect(() => {
    if (asked === null) return;
    if (takes && asked !== "inspection" && bill.can_bill) setBilling("paid");
    else if (takes && bill.agreed_inspection) setBilling("inspection");
    setAddress({}, { replace: true });
  }, [asked, takes, bill.can_bill, bill.agreed_inspection, setAddress]);
  const owed = invoice ? Number(invoice.total) - Number(invoice.returned) - Number(invoice.paid) : 0;
  const free = !!invoice && Number(invoice.total) === 0;

  const remove = async (part: TicketPart) => {
    setBusy(part.id);
    setError("");
    try {
      onBill(await api.removePart(ticket.id, part.id));
    } catch (err) {
      setError(said(err, "مقدرناش نشيل القطعة. جرّب تاني."));
    } finally {
      setBusy("");
    }
  };
  const billed = (done: BilledResult) => {
    setNote({ text: done.already_recorded
      ? tf("الفاتورة كانت اتسجلت من أول مرة: {how}.", { how: done.payments.map((p) => `${t(PAID_BY[p.method])} ${moneyText(p.amount, lang, ticket.price?.currency)}`).join(" + ") || t("من غير فلوس") })
      : "" });
    onBilled(done);
  };
  // Why there is no invoice to make yet; the price's own card has what to do about it.
  const waits = invoice || isClosed(ticket, stages) || !bill.bills ? "" : !ticket.price ? "الفاتورة بتتعمل بعد ما تحدد السعر والعميل يوافق عليه."
    : ticket.price.state !== "approved" ? "الفاتورة بتتعمل بعد ما العميل يوافق على السعر."
    : waitsForEnd ? "فاتورة الكشف بتتعمل مع تسليم الجهاز، أو لما العميل يرفض الإصلاح." : "";
  return (
    <div className="flex flex-col gap-3 text-sm">
      {parts.length === 0 ? <p className="m-0 text-muted-foreground">{t("مفيش قطع على التذكرة.")}</p> : (
        <ul className="m-0 flex list-none flex-col gap-1 p-0" aria-label={t("القطع")}>
          {parts.map((p) => {
            const name = (lang === "en" && p.name_en) || p.name;
            const lowered = Number(p.price) < Number(p.list_price);
            return (
              <li key={p.id} className="flex min-h-11 items-center justify-between gap-3">
                <span className="flex min-w-0 flex-col">
                  <bdi className="font-medium">{name}</bdi>
                  {(Number(p.qty) !== 1 || lowered) && (
                    <span className="text-xs text-muted-foreground">
                      <bdi>{p.qty} × {moneyText(p.price, lang, ticket.price?.currency)}</bdi>
                      {lowered && <> · {t("بدل")} {money(p.list_price)}</>}
                    </span>
                  )}
                </span>
                <span className="flex shrink-0 items-center gap-1">
                  {money(p.total)}
                  {change && (
                    <RowMenu label={tf("إجراءات {name}", { name })}>
                      <DropdownMenuGroup>
                        {can("sales:discount") && <DropdownMenuItem onClick={() => setLowering(p)}>{t("قلّل السعر")}</DropdownMenuItem>}
                        <DropdownMenuItem disabled={busy === p.id} onClick={() => void remove(p)}>{t("شيلها ورجّعها المخزون")}</DropdownMenuItem>
                      </DropdownMenuGroup>
                    </RowMenu>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {(parts.length > 0 || bill.inspection) && !free && (
        <dl className="m-0 flex flex-col gap-1 border-t border-border/60 pt-3">
          {parts.length > 0 && <Sum label={t("القطع")}>{money(bill.parts_total)}</Sum>}
          {bill.labour !== null && <Sum label={t(forInspection(ticket.price) ? "الكشف" : "المصنعية")}>{money(bill.labour)}</Sum>}
          {bill.inspection && <Sum label={t("الكشف")}>{money(bill.inspection)}</Sum>}
        </dl>
      )}
      {bill.over_by !== null && !invoice && (
        <div className="flex flex-col items-start gap-2">
          <p className="m-0 text-warning-ink">
            {tf("القطع أغلى من سعر الإصلاح بـ {amount}. قلّل سعر قطعة، أو غيّر السعر ويوافق عليه العميل.", { amount: moneyText(bill.over_by, lang, ticket.price?.currency) })}
          </p>
          {change && can("repairs:price") && <Button type="button" className={TOUCH} variant="outline" onClick={() => setPricing(true)}>{t("غيّر السعر")}</Button>}
        </div>
      )}
      {invoice && (
        <div className="flex flex-col gap-1 rounded-lg bg-muted/60 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-medium">
              {t("فاتورة")}{" "}
              {can("sales") ? <Link className={`text-primary underline underline-offset-4 ${TOUCH_LINK}`} to={tenantTo(`/sales?sale=${invoice.id}`)}><bdi>{invoice.number}</bdi></Link> : <bdi>{invoice.number}</bdi>}
            </span>
            <Button type="button" className={TOUCH} variant="outline" onClick={() => void printDocument(`/repairs/tickets/${ticket.id}/invoice/print`)}>
              <Printer data-icon="inline-start" />{t("اطبع الفاتورة")}
            </Button>
          </div>
          <span className="font-semibold">{free ? t("مجانية") : money(invoice.total)}</span>
          <span className="text-xs text-muted-foreground">
            {writeWhen(invoice.at, lang, "short")}
            {!free && Number(invoice.paid_before ?? 0) > 0 && <> · {tf("منها {amount} مدفوعة قبل الفاتورة", { amount: moneyText(invoice.paid_before!, lang, ticket.price?.currency) })}</>}
            {!free && <> · {owed > 0 ? tf("باقي {amount} على حساب العميل", { amount: moneyText(owed.toFixed(2), lang, ticket.price?.currency) }) : t("مدفوعة بالكامل")}</>}
            {Number(invoice.returned) > 0 && <> · {tf("رجع منها {amount}", { amount: moneyText(invoice.returned, lang, ticket.price?.currency) })}</>}
          </span>
          {invoice.over_credit_limit && (
            <span className="text-xs text-warning-ink">{tf("العميل عدّى حد الائتمان بـ {amount}.", { amount: moneyText(invoice.over_credit_limit, lang, ticket.price?.currency) })}</span>
          )}
        </div>
      )}
      {!invoice && ticket.unbilled && (
        <div className="flex flex-col gap-1 rounded-lg bg-muted/60 p-3">
          <span className="font-medium text-warning-ink">{t("اتسلّم من غير فاتورة")}</span>
          <bdi>{ticket.unbilled.reason}</bdi>
          <span className="text-xs text-muted-foreground">{ticket.unbilled.by && <><bdi>{ticket.unbilled.by}</bdi> · </>}{writeWhen(ticket.unbilled.at, lang, "short")}</span>
        </div>
      )}
      <Held ticket={ticket} bill={bill} takes={takes} onOpen={setDeposit} />
      {note.text && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p role="status" className="m-0">{note.text}</p>
          {note.print && <Button type="button" className={TOUCH} variant="outline" onClick={() => void printDocument(`/sales/held/${note.print}/receipt`, { lang })}><Printer data-icon="inline-start" />{t("اطبع الإيصال")}</Button>}
        </div>
      )}
      {error && <p role="alert" className="m-0 text-destructive-ink">{error}</p>}
      {waits && manage && (waitsForEnd || !held) && <p className="m-0 text-xs text-muted-foreground">{t(waits)}</p>}
      {!bill.adds && change && parts.length > 0 && (
        <p className="m-0 text-xs text-muted-foreground">
          {t(bill.bills ? "إضافة القطع مقفولة عندكم. اللي على التذكرة يدخل في فاتورتها، أو شيله يرجع المخزون." : "إضافة القطع مقفولة عندكم. شيل اللي على التذكرة عشان يرجع المخزون.")}
        </p>
      )}
      {(adds || takesNow || (takes && bill.can_bill)) && (
        <div className="flex flex-wrap gap-2">
          {takes && bill.can_bill && !waitsForEnd && (
            <Button type="button" className={TOUCH} variant={next === "invoice" ? "default" : "outline"} onClick={() => setBilling("paid")}>{t("اعمل الفاتورة")}</Button>
          )}
          {adds && (
            <Button type="button" className={TOUCH} variant="outline" onClick={() => setAdding(true)}><Plus data-icon="inline-start" />{t("ضيف قطعة")}</Button>
          )}
          {takesNow && <Button type="button" className={TOUCH} variant="outline" onClick={() => { setNote({ text: "" }); setDeposit({ kind: "take" }); }}>{t(takeWord(ticket.price))}</Button>}
          {takesNow && writesBefore && <Button type="button" className={TOUCH} variant="outline" onClick={() => { setNote({ text: "" }); setDeposit({ kind: "before" }); }}>{t("مدفوع قبل ميزان")}</Button>}
          {takes && bill.bills && !invoice && !ticket.cancelled && can("repairs:price") && (
            <Button type="button" className={TOUCH} variant="outline" onClick={() => setBilling("free")}>{t("صيانة مجانية")}</Button>
          )}
        </div>
      )}
      <AddPartDialog open={adding} ticket={ticket} bill={bill} api={api} onSaved={onBill} onClose={() => setAdding(false)} />
      <PriceDialog open={pricing} ticket={ticket} prices={prices} bill={bill} api={api} onClose={() => setPricing(false)} onChanged={onPriced} />
      <LowerPriceDialog part={lowering} ticket={ticket} api={api} onSaved={onBill} onClose={() => setLowering(null)} />
      <DepositDialog window={deposit} ticket={ticket} bill={bill} api={api} onSaved={(now, said) => { onBill(now); setNote(said ?? { text: "" }); }} onClose={() => setDeposit(null)} />
      <InvoiceDialog kind={billing} ticket={ticket} prices={prices} bill={bill} stages={stages} api={api} onBilled={billed} onClose={() => setBilling(null)} />
    </div>
  );
}

function Sum({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="m-0">{children}</dd>
    </div>
  );
}
