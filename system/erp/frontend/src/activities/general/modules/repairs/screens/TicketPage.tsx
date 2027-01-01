/** One repair ticket (`/repairs/tickets/{id}`): the customer, the device with the activity's fields, the
 * fault, both notes and every stage move. It moves and cancels through the same dialogs as the list. */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowRight } from "lucide-react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ListState } from "@/components/app/shared";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Card } from "@/components/kit/card";
import { useAuth } from "@/stores/auth";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { SampleTag } from "@app/components/SampleTag";
import { useIsSample } from "@app/lib/samples";
import { useTenantNav } from "@app/lib/tenant";
import { createRepairsClient, type Ticket, type TicketBill, type TicketDetail } from "../api";
import BillCard from "../components/BillCard";
import { BranchDialog } from "../components/Branches";
import CancelDialog from "../components/CancelDialog";
import CustomerDialog from "../components/CustomerDialog";
import ForCustomer from "../components/ForCustomer";
import { PrivateValue, usePrivate } from "../components/Private";
import StageDialog from "../components/StageDialog";
import { ReturnLines } from "../components/Returns";
import { WarrantyDialog, WarrantyLine } from "../components/Warranty";
import TicketHistory from "../components/TicketHistory";
import TicketPriceCard from "../components/TicketPriceCard";
import { badgeVariant, canCancel, canChange, currentKey, extraSummary, fieldLabel, heldOf, isClosed, nextStep, ticketStageName, TOUCH, TOUCH_LINK, updatedLabel, wentBackUnrepaired } from "../ticketView";
import { callableNumber } from "@app/lib/phone";
import { useStudioWords } from "@app/lib/studioWords";
import "../repairs.css";
import "../repairsStrings";

const API_BASE: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "/api";

function Line({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="m-0 text-sm"><bdi>{children}</bdi></dd>
    </div>
  );
}

export default function TicketPage() {
  const { ticketId = "" } = useParams<{ ticketId: string }>();
  const [, setAddress] = useSearchParams();
  const can = useAuth((s) => s.can);
  const manage = can("repairs:manage");
  const isSample = useIsSample("repair_tickets");
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  useStudioWords();
  const lang = useUILang();
  const api = useMemo(() => createRepairsClient({ baseUrl: API_BASE }), []);
  const [detail, setDetail] = useState<TicketDetail | null>(null);
  const [status, setStatus] = useState<"loading" | "error" | "missing" | "ready">("loading");
  /** The branch it was just sent to, when this person doesn't see that branch's tickets. */
  const [sentTo, setSentTo] = useState<string | null>(null);
  // The server says whether there are parts and an invoice to show; without them the ticket is whole all the same.
  const billable = !!detail?.has_bill;
  const [bill, setBill] = useState<TicketBill | "failed" | null>(null);
  /** How often it was changed here: each time its message for the customer is written again. */
  const [changes, setChanges] = useState(0);
  const [dialog, setDialog] = useState<"stage" | "cancel" | "customer" | "branch" | "warranty" | null>(null);

  // `quiet`: the ticket is on the screen already (its price changed); keep it there while it is read again.
  const load = useCallback(async (quiet = false) => {
    if (!quiet) setStatus("loading");
    try {
      setDetail(await api.get(ticketId));
      setStatus("ready");
    } catch (err) {
      setStatus(err instanceof SiteApiError && (err.status === 404 || err.status === 422) ? "missing" : "error");
    }
  }, [api, ticketId]);
  useEffect(() => { void load(); }, [load]);
  // Read again whenever the ticket changes: its price and stage decide what can be billed.
  const readBill = useCallback(() => {
    if (billable) void api.bill(ticketId).then(setBill).catch((err) => setBill((b) => (err instanceof SiteApiError && err.isNotFound ? null : b ?? "failed")));
  }, [api, billable, ticketId]);
  useEffect(() => { if (detail?.item) readBill(); }, [detail?.item, readBill]);

  const changed = () => setChanges((n) => n + 1);
  const saved = (ticket: Ticket) => {
    changed();
    setDetail((d) => (d ? { ...d, item: ticket } : d));
    // Its new stage may have a message waiting.
    void api.get(ticketId).then(setDetail).catch(() => {});
  };
  const billSaved = (now: TicketBill) => { changed(); setBill(now); };
  const priced = () => { changed(); void load(true); };
  const ticket = detail?.item;
  const stages = detail?.stages ?? [];
  const writes = manage && !!ticket && !isClosed(ticket, stages);
  const privates = usePrivate(detail?.fields ?? [], ticket, writes);
  const callable = !!ticket && (!detail?.phone || !!callableNumber(ticket.customer_phone, detail.phone));
  const canBill = !!bill && bill !== "failed" && bill.can_bill;
  // The inspection they agreed to can be billed alone, when the repair isn't done.
  const canBillInspection = !!bill && bill !== "failed" && !!bill.agreed_inspection && can("repairs:bill");
  // It cost the customer nothing: no price, no invoice and no money taken, once that is known.
  const uncharged = !!ticket && !ticket.price && wentBackUnrepaired(ticket, stages)
    && (!billable || (!!bill && bill !== "failed" && !bill.invoice && heldOf(bill).payments.length === 0));
  const next = ticket ? nextStep(ticket, stages, !!detail?.message_waiting, can, canBill, detail?.prices) : null;
  return (
    <section dir={lang === "en" ? "ltr" : "rtl"} aria-label={t("بيانات التذكرة")} className="flex flex-col gap-4 sm:p-6">
      <Link to={tenantTo("/repairs")} className="inline-flex items-center gap-1 self-start text-sm text-primary hover:underline pointer-coarse:min-h-11">
        <ArrowRight className="size-4 ltr:rotate-180" />{t("كل التذاكر")}
      </Link>
      <ListState
        status={status === "missing" ? "ready" : status}
        isEmpty={status === "missing" || !!sentTo}
        onRetry={() => void load()}
        emptyTitle={sentTo ? tf("الجهاز اتنقل، وتذكرته بقت عند فرع تاني: {branch}", { branch: sentTo }) : t("التذكرة مش موجودة")}
        emptyDescription={sentTo && ticket ? `${t("كود التتبع")}: ${ticket.tracking_code}` : ""}
      >
        {ticket && (
          <>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex flex-col gap-1">
                <h1 className="text-lg font-semibold"><bdi>{ticket.device_label}</bdi></h1>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span dir="ltr">{ticket.tracking_code}</span>
                  <SampleTag show={isSample(ticket.id)} />
                  <Badge variant={badgeVariant(stages, currentKey(ticket))}>{ticketStageName(stages, currentKey(ticket), lang)}</Badge>
                </div>
                <WarrantyLine ticket={ticket} onChange={manage ? () => setDialog("warranty") : undefined} />
                <ReturnLines ticket={ticket} since={detail?.came_back} />
              </div>
              {manage && canChange(ticket) && (
                <div className="flex flex-wrap items-center gap-2">
                  {ticket.warranty && <Button type="button" className={TOUCH} variant="outline" onClick={() => navigate(tenantTo(`/repairs?again=${ticket.id}`))}>{t("الجهاز رجع")}</Button>}
                  <Button type="button" className={TOUCH} variant={next === "stage" ? "default" : "outline"} onClick={() => setDialog("stage")}>{t("تغيير المرحلة")}</Button>
                  {canCancel(ticket) && (
                    <Button type="button" className={TOUCH} variant="outline" onClick={() => setDialog("cancel")}>{t("إلغاء التذكرة")}</Button>
                  )}
                </div>
              )}
            </div>
            <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] lg:grid-rows-[auto_auto_auto_1fr]">
              <Card className="gap-3 p-4">
                <h2 className="m-0 text-xs font-semibold text-muted-foreground">{t("السعر")}</h2>
                <TicketPriceCard ticket={ticket} prices={detail?.prices ?? []} bill={bill === "failed" ? null : bill} uncharged={uncharged} stages={stages} next={next} api={api} onChanged={priced} />
              </Card>
              {billable && bill && (bill === "failed" || bill.adds || bill.parts.length > 0 || bill.invoice || ticket.unbilled || heldOf(bill).payments.length > 0) && (
                <Card className="gap-3 p-4">
                  <h2 className="m-0 text-xs font-semibold text-muted-foreground">{t("القطع والفاتورة")}</h2>
                  {bill === "failed" ? (
                    <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
                      <span>{t("مقدرناش نجيب القطع والفاتورة.")}</span>
                      <Button type="button" className={TOUCH} variant="outline" onClick={() => { setBill(null); readBill(); }}>{t("جرّب تاني")}</Button>
                    </div>
                  ) : (
                    <BillCard ticket={ticket} prices={detail?.prices ?? []} bill={bill} stages={stages} next={next} api={api} onBill={billSaved}
                      onBilled={(done) => { setBill(done.bill); saved(done.item); }} onPriced={priced} />
                  )}
                </Card>
              )}
              <Card className="gap-3 p-4">
                <h2 className="m-0 text-xs font-semibold text-muted-foreground">{t("للعميل")}</h2>
                <ForCustomer ticket={ticket} stages={stages} api={api} changes={changes} quiet={next !== "message"} onSent={() => setDetail((d) => d && { ...d, message_waiting: false })} />
              </Card>
              <Card className="gap-3 p-4 lg:col-start-2 lg:row-start-1 lg:row-span-4">
                <div className="flex items-center justify-between gap-3">
                  <h2 className="m-0 text-xs font-semibold text-muted-foreground">{t("العميل والجهاز")}</h2>
                  {manage && <Button type="button" className={TOUCH} variant="outline" onClick={() => setDialog("customer")}>{t("صحّح الاسم أو الرقم")}</Button>}
                </div>
                <dl className="m-0 grid gap-3 sm:grid-cols-2">
                  <Line label={t("العميل")}>{ticket.customer_name}</Line>
                  <Line label={t("رقم التليفون")}>
                    {isSample(ticket.id) ? <><bdi dir="ltr">{ticket.customer_phone}</bdi> <span className="text-muted-foreground">{t("(رقم تجريبي)")}</span></>
                      : callable ? <a className={TOUCH_LINK} href={`tel:${ticket.customer_phone}`} dir="ltr">{ticket.customer_phone}</a>
                      : <>{ticket.customer_phone} <span className="text-destructive-ink">{t("(مش رقم كامل)")}</span></>}
                  </Line>
                  {!!detail?.branches?.length && (
                    <Line label={t("الفرع")}>
                      <span dir={lang === "en" ? "ltr" : "rtl"} className="flex flex-wrap items-center gap-2">
                        <bdi>{ticket.branch?.name ?? t("مش متسجل")}</bdi>
                        {manage && !isClosed(ticket, stages) && (
                          <Button type="button" className={TOUCH} variant="outline" onClick={() => setDialog("branch")}>{t(ticket.branch ? "انقله لفرع تاني" : "حدد الفرع")}</Button>
                        )}
                      </span>
                    </Line>
                  )}
                  <Line label={t("تاريخ الاستلام")}>{updatedLabel(ticket.created_at)}</Line>
                  <Line label={t("العطل")}>{ticket.fault || t("العطل مش مكتوب")}</Line>
                  {(detail?.fields ?? []).map((f) => {
                    if (privates.includes(f)) return <Line key={f.key} label={fieldLabel(f, lang)}><PrivateValue key={ticket.id} field={f} ticket={ticket} api={api} onSaved={writes ? saved : undefined} /></Line>;
                    const text = extraSummary([f], ticket.extra, lang);
                    return text ? <Line key={f.key} label={text.slice(0, text.indexOf(": "))}>{text.slice(text.indexOf(": ") + 2)}</Line> : null;
                  })}
                  {ticket.public_note && <Line label={t("اتقال للعميل")}>{ticket.public_note}</Line>}
                  {ticket.internal_note && <Line label={t("ملاحظة للفريق")}>{ticket.internal_note}</Line>}
                </dl>
              </Card>
              <Card className="p-4"><TicketHistory ticket={ticket} stages={stages} api={api} /></Card>
            </div>
            <StageDialog ticket={dialog === "stage" ? ticket : null} stages={stages} fields={detail?.fields ?? []} api={api} onSaved={saved} onClose={() => setDialog(null)}
              onInvoice={(canBill && can("repairs:bill")) || canBillInspection ? () => { setDialog(null); setAddress({ invoice: "1" }, { replace: true }); } : undefined} />
            <WarrantyDialog ticket={dialog === "warranty" ? ticket : null} handedOver={detail?.handed_over_on} api={api} onSaved={saved} onClose={() => setDialog(null)} />
            <CustomerDialog ticket={dialog === "customer" ? ticket : null} rule={detail?.phone ?? null} api={api} onSaved={saved} onClose={() => setDialog(null)} />
            <BranchDialog ticket={dialog === "branch" ? ticket : null} branches={detail?.branches ?? []} sees={detail?.sees} api={api}
              onSaved={(now) => (now.branch && detail?.sees && !detail.sees.includes(now.branch.id) ? setSentTo(now.branch.name) : saved(now))} onClose={() => setDialog(null)} />
            <CancelDialog ticket={dialog === "cancel" ? ticket : null} stages={stages} fields={detail?.fields ?? []} api={api} onSaved={saved} onClose={() => setDialog(null)}
              onInspection={(_, done) => {
                setDialog(null);
                if (!done) return setAddress({ invoice: "inspection" }, { replace: true });
                setBill(done.bill);
                saved(done.item);
              }} />
          </>
        )}
      </ListState>
    </section>
  );
}
