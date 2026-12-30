import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Input } from "@/components/kit/input";
import { Textarea } from "@/components/kit/textarea";
import { Select } from "@/components/ui";
import { api as erp } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import type { Stage } from "@app/framework/stages";
import { type Account, ofBranch } from "@app/components/accounts";
import { useBranch } from "@app/components/AppShell";
import Choices from "@app/components/Choices";
import { newLocalId } from "@app/lib/offline";
import { shiftHere } from "@app/lib/saleSync";
import { useTenantNav } from "@app/lib/tenant";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { BilledResult, PayMethod, RepairsClient, Ticket, TicketBill, TicketPrice } from "../api";
import { forInspection, handOver, INSPECTION_LAST, said, ticketStageName, TOUCH } from "../ticketView";

export const PAID_BY: Record<PayMethod | "card" | "held", string> = {
  cash: "كاش", wallet: "محفظة", bank: "تحويل بنكي", card: "كارت", credit: "على الحساب", held: "مدفوع قبل كده",
};
const NO_SHIFT = "مفيش وردية مفتوحة ليك في الفرع ده.";
const METHODS: PayMethod[] = ["cash", "wallet", "bank", "credit"];

type Props = { ticket: Ticket; prices: TicketPrice[]; bill: TicketBill; stages: Stage[]; api: RepairsClient; onBilled: (done: BilledResult) => void; onClose: () => void };

/** Bill the repair, take its money and hand the device over, in one press. `free`: a repair nobody pays for, which
 * keeps its parts' costs and says why. */
export default function InvoiceDialog({ kind, ...rest }: Props & { kind: "paid" | "free" | null }) {
  const lang = useUILang();
  return (
    <Dialog open={!!kind} onOpenChange={(next) => !next && rest.onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {kind && <InvoiceForm free={kind === "free"} {...rest} />}
      </DialogContent>
    </Dialog>
  );
}

function InvoiceForm({ free, ticket, prices, bill, stages, api, onBilled, onClose }: Props & { free: boolean }) {
  const lang = useUILang();
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  const { branchId } = useBranch();
  const branch = bill.branch_id ?? branchId;
  // One for this dialog: pressed again after the network dropped, the answer is what the first press recorded.
  const [request] = useState(newLocalId);
  const [method, setMethod] = useState<PayMethod>("cash");
  const [wallet, setWallet] = useState("");
  const [customer, setCustomer] = useState("");
  const [reason, setReason] = useState("");
  const over = handOver(ticket, stages, prices);
  const [hand, setHand] = useState(!!over?.next);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const wallets = useQuery({ queryKey: ["wallets"], queryFn: () => erp.get<Account[]>("/wallets"), enabled: method === "wallet" });
  const offered = ofBranch(wallets.data, branch);
  const shift = useQuery({ queryKey: ["shift", "topbar", branch], queryFn: () => shiftHere(branch!), enabled: !free && !!branch && can("shifts|shifts:own") });
  // Known before he presses for cash; for the rest it is the till's setting, and the server says.
  const noShift = error === NO_SHIFT || (!free && method === "cash" && shift.isSuccess && !shift.data);
  const missing = free ? (reason.trim().length < 3 ? "اكتب السبب عشان نسجّلها مجانية." : "")
    : method === "wallet" && !wallet ? "اختار المحفظة الأول." : method === "credit" && !customer ? "اختار صاحب الحساب الأول." : "";
  const [pressed, setPressed] = useState(false);
  const ask = pressed && missing && <p id="repair-invoice-missing" role="alert" className="m-0 text-xs text-destructive-ink">{t(missing)}</p>;
  const money = (amount: string) => moneyText(amount, lang, ticket.price?.currency);
  // What the one price is made of, when it is for more than one thing.
  const made = free || bill.labour === null ? "" : bill.parts.length > 0
    ? bill.inspection ? "القطع {parts} والمصنعية {labour} والكشف {inspection}" : forInspection(ticket.price) ? "القطع {parts} والكشف {labour}" : "القطع {parts} والمصنعية {labour}"
    : bill.inspection ? "الإصلاح {labour} والكشف {inspection}" : "";

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (missing) return setPressed(true);
    setBusy(true);
    setError("");
    try {
      onBilled(await api.invoice(ticket.id, {
        request_id: request,
        price_id: free ? null : ticket.price?.id ?? null,
        free_reason: free ? reason.trim() : null,
        warehouse_id: branch,
        customer_id: !free && method === "credit" ? customer : null,
        payments: free ? [] : [{ method, wallet_id: method === "wallet" ? wallet : null }],
        stage: over && hand ? over.stage.id : null,
      }));
      onClose();
    } catch (err) {
      const why = said(err, "مقدرناش نعمل الفاتورة. جرّب تاني.");
      setError(/وردية|shift/i.test(why) ? NO_SHIFT : why);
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
      {!free && ticket.price && <bdi className="text-2xl font-semibold">{money(ticket.price.amount)}</bdi>}
      {free ? (
        <div className="flex flex-col gap-1.5 text-sm">
          <label htmlFor="repair-free-reason">{t("السبب")}</label>
          <Textarea id="repair-free-reason" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} placeholder={t("مثال: نفس العطل رجع بعد أسبوع")}
            aria-invalid={!!ask} aria-describedby={ask ? "repair-invoice-missing" : undefined} />
          {ask}
        </div>
      ) : (
        <div className="flex flex-col gap-2 text-sm">
          <span id="repair-pay">{t("الدفع")}</span>
          <Choices labelledBy="repair-pay" picked={method} onPick={(m) => { if (m) { setMethod(m); setError(""); setPressed(false); } }} options={METHODS.map((id) => ({ id, name: t(PAID_BY[id]) }))} />
          {method === "wallet" && (wallets.data && !offered.length ? <p className="m-0 text-muted-foreground">{t("مفيش محافظ لسه. ضيفها من «الخزائن».")}</p> : (
            <Select aria-label={t("المحفظة")} className="h-11" value={wallet} onChange={(e) => setWallet(e.target.value)}>
              <option value="">{t("اختار المحفظة")}</option>
              {offered.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </Select>
          ))}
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
      {!free && forInspection(ticket.price) && !(over && hand) && <p className="m-0 text-sm text-warning-ink">{t(INSPECTION_LAST)}</p>}
      {error && error !== NO_SHIFT && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      {noShift && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/60 p-3 text-sm">
          <span role={error === NO_SHIFT ? "alert" : undefined} className={error === NO_SHIFT ? "text-destructive-ink" : undefined}>{t(NO_SHIFT)}</span>
          {can("shifts|shifts:own") && <Button className={TOUCH} variant="outline" nativeButton={false} render={<Link to={tenantTo("/shifts")} />}>{t("افتح وردية")}</Button>}
        </div>
      )}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={busy}>{t(free ? "سجّلها مجانية" : "اعمل الفاتورة")}</Button>
      </DialogFooter>
    </form>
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
