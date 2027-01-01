import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Input } from "@/components/kit/input";
import { Textarea } from "@/components/kit/textarea";
import { api as erp } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import type { Stage } from "@app/framework/stages";
import { useBranch } from "@app/components/AppShell";
import Choices from "@app/components/Choices";
import { newLocalId } from "@app/lib/offline";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { BilledResult, PayMethod, RepairsClient, Ticket, TicketBill, TicketPrice } from "../api";
import { agreedInspection, beforeIn, endsRepair, forInspection, handOver, heldOf, INSPECTION_LAST, said, settle, ticketStageName, TOUCH } from "../ticketView";
import { OutOfWhere, useOutOf } from "./PaidBefore";
import { NO_SHIFT, NoShift, PayBy, shiftOr, useNoShift, usePay } from "./Pay";
import { showDays, useWarranty, WarrantyField } from "./Warranty";

const METHODS: PayMethod[] = ["cash", "wallet", "bank", "card", "credit"];

type Props = { ticket: Ticket; prices: TicketPrice[]; bill: TicketBill; stages: Stage[]; api: RepairsClient; onBilled: (done: BilledResult) => void; onClose: () => void };

/** `free`: a repair nobody pays for, which keeps its parts' costs and says why. `inspection`: the repair isn't done, so only the
 * inspection they agreed to before it is billed. */
export type InvoiceKind = "paid" | "free" | "inspection";
type Rest = "back" | "account" | "keep";

/** Bill the repair, take what is left of its money and hand the device over, in one press. */
export default function InvoiceDialog({ kind, ...rest }: Props & { kind: InvoiceKind | null }) {
  const lang = useUILang();
  return (
    <Dialog open={!!kind} onOpenChange={(next) => !next && rest.onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {kind && <InvoiceForm free={kind === "free"} alone={kind === "inspection"} {...rest} ticket={kind === "inspection" ? { ...rest.ticket, price: agreedInspection(rest.prices) } : rest.ticket} />}
      </DialogContent>
    </Dialog>
  );
}

function InvoiceForm({ free, alone, ticket, prices, bill, stages, api, onBilled, onClose }: Props & { free: boolean; alone: boolean }) {
  const lang = useUILang();
  const can = useAuth((s) => s.can);
  const { branchId } = useBranch();
  const branch = bill.branch_id ?? branchId;
  // One for this dialog: pressed again after the network dropped, the answer is what the first press recorded.
  const [request] = useState(newLocalId);
  const pay = usePay(branch), { method } = pay;
  const out = useOutOf();
  const [customer, setCustomer] = useState("");
  // Back under its warranty, that is the reason; it is still theirs to decide.
  const [reason, setReason] = useState(free && ticket.returned?.covered ? tf("ضمان {code}", { code: ticket.returned.tracking_code }) : "");
  const [rest, setRest] = useState<Rest | null>(null);
  const over = handOver(ticket, stages, prices);
  const [hand, setHand] = useState(alone ? !!over : !!over?.next);
  const warranty = useWarranty(ticket, !!over && hand && !alone && endsRepair(ticket, stages, over.stage.id));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // What was paid before comes off by itself: they pay what is left, or are owed what is over.
  const held = heldOf(bill).total;
  const before = Number(held) > 0;
  const due = settle(ticket.price?.amount ?? "0", held);
  const pays = !free && Number(due.left) > 0;
  const owed = free ? null : due.over;
  // Known before he presses for cash; for the rest it is the till's setting, and the server says.
  const noShift = useNoShift(branch, pays && method === "cash") || error === NO_SHIFT;
  const missing = free ? (reason.trim().length < 3 ? "اكتب السبب عشان نسجّلها مجانية." : "")
    : owed ? (!rest ? "اختار الباقي للعميل يروح فين." : rest === "account" && !customer ? "اختار صاحب الحساب الأول." : "")
    : !pays ? ""
    : pay.missing || (method === "credit" && !customer ? "اختار صاحب الحساب الأول." : "");
  const [pressed, setPressed] = useState(false);
  const old = owed && rest === "back" ? beforeIn(heldOf(bill), owed) : null;
  const ask = pressed && missing && <p id="repair-invoice-missing" role="alert" className="m-0 text-xs text-destructive-ink">{t(missing)}</p>;
  const money = (amount: string) => moneyText(amount, lang, ticket.price?.currency);
  // What the one price is made of, when it is for more than one thing.
  const made = free || alone || bill.labour === null ? "" : bill.parts.length > 0
    ? bill.inspection ? "القطع {parts} والمصنعية {labour} والكشف {inspection}" : forInspection(ticket.price) ? "القطع {parts} والكشف {labour}" : "القطع {parts} والمصنعية {labour}"
    : bill.inspection ? "الإصلاح {labour} والكشف {inspection}" : "";

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (missing || (old && out.missing)) return setPressed(true);
    if (warranty.wrong) return showDays();
    setBusy(true);
    setError("");
    try {
      onBilled(await api.invoice(ticket.id, {
        request_id: request,
        price_id: free ? null : ticket.price?.id ?? null,
        ...(alone ? { inspection_only: true as const } : {}),
        free_reason: free ? reason.trim() : null,
        warehouse_id: branch,
        customer_id: (pays && method === "credit") || (owed && rest === "account") ? customer : null,
        payments: pays ? [pay.sent] : [],
        stage: over && hand ? over.stage.id : null,
        ...warranty.sent,
        ...(owed && rest && rest !== "keep" ? { rest } : {}),
        ...(old ? { before_from: out.sent } : {}),
      }));
      onClose();
    } catch (err) {
      setError(shiftOr(said(err, "مقدرناش نعمل الفاتورة. جرّب تاني.")));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t(free ? "صيانة مجانية" : forInspection(ticket.price) ? "فاتورة الكشف" : "فاتورة الصيانة")}</DialogTitle>
        <DialogDescription className="text-start">
          {free ? t(bill.parts.length ? "العميل مش هيدفع حاجة. القطع بتتسجل فاتورة بصفر عشان تكلفتها تبان." : "العميل مش هيدفع حاجة.")
            : made ? tf(made, { parts: money(bill.parts_total), labour: money(bill.labour!), inspection: money(bill.inspection ?? "0") }) : t("السعر اللي العميل وافق عليه.")}
        </DialogDescription>
      </DialogHeader>
      {!free && ticket.price && (before ? (
        <dl className="m-0 flex flex-col gap-1.5 text-sm">
          <Row label={t(forInspection(ticket.price) ? "الكشف" : "السعر")}>{money(ticket.price.amount)}</Row>
          <Row label={t("مدفوع قبل الفاتورة")}>{money(held)}</Row>
          <div className="flex items-baseline justify-between gap-3 border-t border-border/60 pt-2">
            <dt className="font-medium">{t(owed ? "الباقي للعميل" : "الباقي على العميل")}</dt>
            <dd className="m-0"><bdi className="text-2xl font-semibold">{money(owed ?? due.left)}</bdi></dd>
          </div>
        </dl>
      ) : <bdi className="text-2xl font-semibold">{money(ticket.price.amount)}</bdi>)}
      {free && before && <p className="m-0 text-sm text-warning-ink">{tf("العميل دافع {amount} قبل كده، وهتفضل محفوظة له. رجّعها بعد ما تسجّلها مجانية.", { amount: money(held) })}</p>}
      {free ? (
        <div className="flex flex-col gap-1.5 text-sm">
          <label htmlFor="repair-free-reason">{t("السبب")}</label>
          <Textarea id="repair-free-reason" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("مثال: نفس العطل رجع بعد أسبوع")}
            aria-invalid={!!ask} aria-describedby={ask ? "repair-invoice-missing" : undefined} />
          {ask}
        </div>
      ) : owed ? (
        <div className="flex flex-col gap-2 text-sm">
          <span id="repair-rest">{tf("العميل دافع أكتر من السعر. {amount} يروحوا فين؟", { amount: money(owed) })}</span>
          <Choices labelledBy="repair-rest" picked={rest} onPick={(r) => { setRest(r); setError(""); setPressed(false); }} options={[
            ...(can("sales:return") ? [{ id: "back" as const, name: t("رجّعهم دلوقتي") }] : []),
            { id: "account" as const, name: t("على حساب العميل") }, { id: "keep" as const, name: t("سيبهم محفوظين له") }]} />
          {old && <OutOfWhere amount={money(old)} branch={branch} out={out} ask={pressed} onPick={() => setError("")} />}
          {rest === "account" && <><CustomerSearch name={ticket.customer_name} picked={customer} onPick={setCustomer} /><p className="m-0 text-xs text-muted-foreground">{t("لو عليه فاتورة قديمة، هتسددها الأول.")}</p></>}
          {rest === "keep" && <p className="m-0 text-xs text-muted-foreground">{t("هيفضلوا على التذكرة لحد ما حد معاه صلاحية المرتجعات يرجّعهم.")}</p>}
          {ask}
        </div>
      ) : !pays ? <p className="m-0 text-sm text-muted-foreground">{t("مدفوعة بالكامل. مفيش فلوس تتدفع دلوقتي.")}</p> : (
        <div className="flex flex-col gap-2 text-sm">
          <PayBy methods={METHODS} pay={pay} onPick={() => { setError(""); setPressed(false); }} />
          {method === "credit" && <CustomerSearch name={ticket.customer_name} picked={customer} onPick={setCustomer} />}
          {ask}
        </div>
      )}
      {over && (
        <label className="repairs-choice" data-selected={hand ? "true" : "false"}>
          <input type="checkbox" checked={hand} onChange={(e) => setHand(e.target.checked)} />
          <span>{tf("وسلّم الجهاز دلوقتي (المرحلة تبقى «{stage}»)", { stage: ticketStageName(stages, over.stage.id, lang) })}</span>
        </label>
      )}
      {warranty.asked && <WarrantyField typed={warranty.typed} onType={warranty.setTyped} />}
      {!free && !alone && forInspection(ticket.price) && !(over && hand) && <p className="m-0 text-sm text-warning-ink">{t(INSPECTION_LAST)}</p>}
      {error && error !== NO_SHIFT && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      {noShift && <NoShift refused={error === NO_SHIFT} />}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={busy}>{t(free ? "سجّلها مجانية" : "اعمل الفاتورة")}</Button>
      </DialogFooter>
    </form>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="m-0"><bdi>{children}</bdi></dd>
    </div>
  );
}

/** Whose account it goes on: only a customer of the shop has one. */
function CustomerSearch({ name, picked, onPick }: { name: string; picked: string; onPick: (id: string) => void }) {
  const [typed, setTyped] = useState(name);
  const search = typed.trim();
  const found = useQuery({
    queryKey: ["repair-customer", search],
    queryFn: () => erp.get<{ id: string; name: string; phone: string | null }[]>("/customers", { search, limit: 6 }),
    enabled: search.length > 1,
  });
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1.5" htmlFor="repair-account">
        <span>{t("على حساب مين؟")}</span>
        <Input id="repair-account" className="pointer-coarse:h-11" autoComplete="off" value={typed} onChange={(e) => { setTyped(e.target.value); onPick(""); }} />
      </label>
      {found.data?.map((c) => (
        <label key={c.id} className="repairs-choice" data-selected={picked === c.id ? "true" : "false"}>
          <input type="radio" name="repair-account" checked={picked === c.id} onChange={() => onPick(c.id)} />
          <span><bdi>{c.name}</bdi>{c.phone && <> · <bdi dir="ltr">{c.phone}</bdi></>}</span>
        </label>
      ))}
      {found.data?.length === 0 && <p className="m-0 text-muted-foreground">{t("مش موجود في عملاء المحل. ضيفه من «العملاء» الأول.")}</p>}
    </div>
  );
}
