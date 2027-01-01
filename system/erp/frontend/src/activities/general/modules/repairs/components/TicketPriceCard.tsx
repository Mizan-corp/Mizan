import { AmountInput } from "@app/components/AmountInput";
import Choices from "@app/components/Choices";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import { useAuth } from "@/stores/auth";
import { writeWhen, type Stage } from "@app/framework/stages";
import { useTenantNav } from "@app/lib/tenant";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { PriceAnswer, PricedService, PricePurpose, RepairsClient, Ticket, TicketBill, TicketPrice } from "../api";
import { agreedInspection, forInspection, heldOf, isClosed, PRICE_STATE, priceText, repairPart, repairRefused, settle, sum, type Step, typedAmount, TOUCH, TOUCH_LINK } from "../ticketView";

const VIA: Record<NonNullable<TicketPrice["answered_via"]>, string> = {
  counter: "في المحل",
  phone: "بالتليفون أو واتساب",
  site: "من صفحة التتبع",
};

/** The repair's one total price, or the inspection's when nothing is repaired, and the customer's answer to it. An answer is for the exact price on the
 * screen: a changed one asks the customer again, and the ones before it stay listed. */
export default function TicketPriceCard({ ticket, prices, bill, uncharged = false, stages, next, api, onChanged }: {
  ticket: Ticket; prices: TicketPrice[]; bill: TicketBill | null; uncharged?: boolean; stages: Stage[]; next: Step | null; api: RepairsClient; onChanged: () => void;
}) {
  const can = useAuth((s) => s.can);
  const lang = useUILang();
  const { tenantTo } = useTenantNav();
  const [pricing, setPricing] = useState(false);
  const [answer, setAnswer] = useState<PriceAnswer | null>(null);
  const price = ticket.price ?? null;
  const open = !isClosed(ticket, stages);
  // Its invoice holds the ticket's price: said here, before someone types another.
  const billed = open && forInspection(price) ? bill?.invoice : null;
  const facts = (p: TicketPrice) => [
    tf("اتحدد {when}", { when: writeWhen(p.set_at, lang, "short") }) + (p.set_by ? ` · ${p.set_by}` : ""),
    p.answered_via && `${t(PRICE_STATE[p.state].label)} ${t(VIA[p.answered_via])} · ${writeWhen(p.answered_at, lang, "short")}`
      + (p.answered_by ? ` · ${tf("سجّلها {name}", { name: p.answered_by })}` : ""),
  ].filter(Boolean) as string[];
  return (
    <div className="flex flex-col gap-3 text-sm">
      {price ? (
        <div className="flex flex-col gap-1.5">
          {forInspection(price) && <p className="m-0">{t("سعر الكشف بس")}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <bdi className="text-xl font-semibold">{priceText(price, lang)}</bdi>
            <Badge variant={PRICE_STATE[price.state].tone}>{t(PRICE_STATE[price.state].label)}</Badge>
          </div>
          {price.inspection && (
            <p className="m-0">
              {Number(price.inspection) ? tf("الإصلاح {repair} والكشف {inspection}", {
                repair: moneyText(repairPart(price), lang, price.currency), inspection: moneyText(price.inspection, lang, price.currency),
              }) : t("الكشف مخصوم من الإصلاح")}
            </p>
          )}
          {price.note && <p className="m-0"><bdi>{price.note}</bdi></p>}
          {facts(price).map((line) => <p key={line} className="m-0 text-xs text-muted-foreground">{line}</p>)}
        </div>
      ) : (
        <p className="m-0 text-muted-foreground">{t(uncharged ? "اتسلّم للعميل من غير تكلفة إصلاح." : "لسه مفيش سعر للإصلاح.")}</p>
      )}
      {billed && (
        <p className="m-0 text-warning-ink">
          {t("الكشف اتعمله فاتورة. رجّعها الأول عشان تحدد سعر الإصلاح")}{": "}
          {can("sales") ? <Link className={`text-primary underline underline-offset-4 ${TOUCH_LINK}`} to={tenantTo(`/sales?sale=${billed.id}`)}>{t("فاتورة")} <bdi>{billed.number}</bdi></Link>
            : <>{t("فاتورة")} <bdi>{billed.number}</bdi></>}
        </p>
      )}
      {open && !billed && (
        <div className="flex flex-wrap gap-2">
          {price && can("repairs:manage") && price.state !== "approved" && (
            <Button type="button" className={TOUCH} variant={next === "answer" ? "default" : "outline"} onClick={() => setAnswer("approved")}>{t("العميل وافق")}</Button>
          )}
          {price && can("repairs:manage") && price.state !== "declined" && (
            <Button type="button" className={TOUCH} variant="outline" onClick={() => setAnswer("declined")}>{t("العميل رفض")}</Button>
          )}
          {can("repairs:price") && (
            <Button type="button" className={TOUCH} variant={next === "price" ? "default" : "outline"} onClick={() => setPricing(true)}>
              {t(price ? "غيّر السعر" : "حدد السعر")}
            </Button>
          )}
        </div>
      )}
      {prices.length > 1 && (
        <details>
          <summary className="cursor-pointer text-xs text-muted-foreground">{tf("الأسعار اللي قبله ({n})", { n: prices.length - 1 })}</summary>
          <ul className="m-0 mt-2 flex list-none flex-col gap-2 p-0">
            {prices.slice(1).map((p) => (
              <li key={p.id} className="border-s-2 ps-3 text-xs">
                <bdi className="font-medium">{priceText(p, lang)}</bdi>{forInspection(p) && <> · {t("الكشف")}</>} · {t(p.state === "asked" ? "اتغيّر قبل رد العميل" : PRICE_STATE[p.state].label)}
                {p.note && <> · <bdi>{p.note}</bdi></>}
                {facts(p).map((line) => <div key={line} className="text-muted-foreground">{line}</div>)}
              </li>
            ))}
          </ul>
        </details>
      )}
      <PriceDialog open={pricing} ticket={ticket} prices={prices} bill={bill} api={api} onClose={() => setPricing(false)} onChanged={onChanged} />
      <AnswerDialog answer={answer} ticket={ticket} api={api} onClose={() => setAnswer(null)} onChanged={onChanged} />
    </div>
  );
}

/** Give the repair a price, or another one. */
export function PriceDialog({ open, ticket, prices, bill, api, onClose, onChanged }: {
  open: boolean; ticket: Ticket; prices: TicketPrice[]; bill: TicketBill | null; api: RepairsClient; onClose: () => void; onChanged: () => void;
}) {
  const lang = useUILang();
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        <PriceForm ticket={ticket} prices={prices} bill={bill} api={api} onClose={onClose} onChanged={onChanged} />
      </DialogContent>
    </Dialog>
  );
}

/** "80.00" as people type it. */
const bare = (amount: string) => amount.replace(/\.00$/, "");

function PriceForm({ ticket, prices, bill, api, onClose, onChanged }: {
  ticket: Ticket; prices: TicketPrice[]; bill: TicketBill | null; api: RepairsClient; onClose: () => void; onChanged: () => void;
}) {
  const lang = useUILang();
  const price = ticket.price;
  const [purpose, setPurpose] = useState<PricePurpose>(price?.purpose ?? "repair");
  const inspection = purpose === "inspection";
  // Each of the two starts from the last price given for it.
  const last = (of: PricePurpose) => prices.find((p) => p.purpose === of);
  const start = (of: PricePurpose) => ({ typed: last(of) ? bare(repairPart(last(of)!)) : "", note: last(of)?.note ?? "" });
  const [drafts, setDrafts] = useState(() => ({ repair: start("repair"), inspection: start("inspection") }));
  const { typed, note } = drafts[purpose];
  // One of the shop's services fills the amount and what it covers, both still theirs to change; the invoice names it.
  const services = useQuery({ queryKey: ["repairs", "services"], queryFn: () => api.services(), retry: false }).data?.items ?? [];
  const [service, setService] = useState(last("repair")?.offering_id ?? null);
  const chosen = services.find((s) => s.id === service);
  const nameOf = (s: PricedService) => (lang === "en" && s.name_en) || s.name;
  const pick = (id: string | null) => {
    setService(id);
    const of = services.find((s) => s.id === id);
    if (of) write({ typed: bare(of.price), note: of.name });
  };
  const write = (change: { typed?: string; note?: string }) => setDrafts((d) => ({ ...d, [purpose]: { ...d[purpose], ...change } }));
  // An inspection they agreed to: whether it comes off the repair is asked once, and shown as answered from then on.
  const agreed = agreedInspection(prices);
  const [off, setOff] = useState<boolean | null>(() => {
    const said = agreed && prices.slice(0, prices.indexOf(agreed)).find((p) => p.inspection);
    return said ? !Number(said.inspection) : null;
  });
  const asks = !inspection && !!agreed;
  // A service stopped since the last price is no longer offered, and that price keeps its name until it covers something else.
  const named = !inspection && (chosen || note === last("repair")?.note) ? service : null;
  // A note to the customer from before this price may name another amount beside it.
  const [clear, setClear] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = typedAmount(typed);
  const money = (value: string) => moneyText(value, lang, price?.currency);
  // Less than what they paid already: said now, before they are asked to agree to it.
  const held = bill ? heldOf(bill).total : "0";
  const over = amount && Number(held) > 0 ? settle(asks && off === false ? sum(amount, agreed.amount) : amount, held).over : null;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!amount || (asks && off === null) || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.setPrice(ticket.id, { amount, purpose, inspection: asks ? { price_id: agreed.id, off: off! } : null, note: note.trim() || null, ...(named && { offering_id: named }), clear_public_note: !!ticket.public_note && clear });
      onChanged();
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نحفظ السعر."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t(inspection ? "سعر الكشف" : "سعر الإصلاح")}</DialogTitle>
        <DialogDescription className="text-start">
          {t(inspection ? "للكشف لوحده. العميل بيوافق على المبلغ ده بالظبط." : "سعر واحد للإصلاح كله. العميل بيوافق على المبلغ ده بالظبط.")}
        </DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <span id="repair-price-for">{t("السعر ده مقابل إيه؟")}</span>
        <Choices labelledBy="repair-price-for" picked={purpose} onPick={(p) => p && setPurpose(p)}
          options={[{ id: "repair", name: t("الإصلاح") }, { id: "inspection", name: t("الكشف بس") }]} />
        {inspection && bill?.adds && !repairRefused(prices) && <p className="m-0 text-xs text-muted-foreground">{t("تقدر تستلم فلوس الكشف دلوقتي من غير فاتورة. فاتورته بتتعمل في الآخر.")}</p>}
      </div>
      {!inspection && services.length > 0 && (
        <div className="flex flex-col gap-1.5 text-sm">
          <span id="repair-price-service">{t("واحدة من خدماتك (اختياري)")}</span>
          <div className="-m-1 max-h-44 overflow-y-auto p-1">
            <Choices labelledBy="repair-price-service" picked={chosen ? chosen.id : null} onPick={pick}
              options={services.map((s) => ({ id: s.id, name: s.price_from ? tf("{name} · من {price}", { name: nameOf(s), price: money(s.price) }) : `${nameOf(s)} · ${money(s.price)}` }))} />
          </div>
        </div>
      )}
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-price">{t("المبلغ")}</label>
        <AmountInput id="repair-price" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" positive value={typed} onChange={(next) => write({ typed: next })}
          note={!typed.trim() && t("اكتب المبلغ عشان تقدر تحفظ.")} />
      </div>
      {asks && (
        <div className="flex flex-col gap-1.5 text-sm">
          <span id="repair-price-inspection">{tf("العميل وافق على كشف بـ {amount}. هيتحسب إزاي؟", { amount: money(agreed.amount) })}</span>
          <Choices labelledBy="repair-price-inspection" picked={off === null ? null : off ? "off" : "on"} onPick={(p) => p && setOff(p === "off")}
            options={[{ id: "off", name: t("يتخصم من الإصلاح") }, { id: "on", name: t("يتدفع فوق الإصلاح") }]} />
          <p className="m-0 text-xs text-muted-foreground">
            {off === null ? t("اختار عشان تقدر تحفظ.") : amount && tf("العميل هيدفع {total} للإصلاح والكشف مع بعض.", { total: money(off ? amount : sum(amount, agreed.amount)) })}
          </p>
        </div>
      )}
      <label className="flex flex-col gap-1.5 text-sm" htmlFor="repair-price-note">
        <span>{t("بيشمل إيه (اختياري، العميل بيشوفه)")}</span>
        <Textarea id="repair-price-note" rows={2} maxLength={500} value={note} onChange={(e) => write({ note: e.target.value })} placeholder={t(inspection ? "مثال: فحص الجهاز وتحديد العطل" : "مثال: تغيير الشاشة")} />
      </label>
      {ticket.public_note && (
        <label className="repairs-choice" data-selected={clear ? "true" : "false"}>
          <input type="checkbox" checked={clear} onChange={(e) => setClear(e.target.checked)} />
          <span>{t("شيل الملاحظة القديمة اللي العميل بيشوفها:")} <bdi>{ticket.public_note}</bdi></span>
        </label>
      )}
      {price?.state === "approved" && !(forInspection(price) && !inspection) && (
        <p className="m-0 text-sm text-warning-ink">
          {tf("العميل وافق على {amount}. لو غيّرت المبلغ أو اللي بيشمله، موافقته دي بتسقط ولازم تسأله تاني.", { amount: priceText(price, lang) })}
        </p>
      )}
      {over && (
        <p role="status" className="m-0 text-sm text-warning-ink">
          {tf("العميل دافع {held} قبل الفاتورة، يعني أكتر من السعر ده. هيبقى له {over}، وهتختار مع الفاتورة ترجع له ولا تتحط على حسابه.", { held: money(held), over: money(over) })}
        </p>
      )}
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" disabled={!amount || (asks && off === null) || busy}>{t(busy ? "جارٍ الحفظ..." : "احفظ السعر")}</Button>
      </DialogFooter>
    </form>
  );
}

function AnswerDialog({ answer, ticket, api, onClose, onChanged }: {
  answer: PriceAnswer | null; ticket: Ticket; api: RepairsClient; onClose: () => void; onChanged: () => void;
}) {
  const lang = useUILang();
  return (
    <Dialog open={!!answer} onOpenChange={(next) => !next && onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {answer && ticket.price && <AnswerForm answer={answer} ticket={ticket} asked={ticket.price} api={api} onClose={onClose} onChanged={onChanged} />}
      </DialogContent>
    </Dialog>
  );
}

function AnswerForm({ answer, ticket, asked, api, onClose, onChanged }: {
  answer: PriceAnswer; ticket: Ticket; asked: TicketPrice; api: RepairsClient; onClose: () => void; onChanged: () => void;
}) {
  const lang = useUILang();
  // The price the clerk read out: one that changes under this dialog isn't what the customer answered.
  const [price] = useState(asked);
  const [via, setVia] = useState<"counter" | "phone">("counter");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = priceText(price, lang);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.answerPrice(ticket.id, { price_id: price.id, answer, via });
      onChanged();
      onClose();
    } catch (err) {
      setError(err instanceof Error && err.message ? err.message : t("مقدرناش نسجّل رد العميل."));
      onChanged(); // the price may have changed: show what counts now
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t(answer === "approved" ? "العميل وافق على السعر" : "العميل رفض السعر")}</DialogTitle>
        <DialogDescription className="text-start">{t("هيتسجّل باسمك وبالوقت.")}</DialogDescription>
      </DialogHeader>
      <p className="m-0 text-xl font-semibold"><bdi>{amount}</bdi></p>
      {price.note && <p className="m-0 text-sm"><bdi>{price.note}</bdi></p>}
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t("رد عليك إزاي؟")}</legend>
        {(["counter", "phone"] as const).map((v) => (
          <label key={v} className="repairs-choice" data-selected={via === v ? "true" : "false"}>
            <input type="radio" name="price-via" value={v} checked={via === v} onChange={() => setVia(v)} />
            <span>{t(VIA[v])}</span>
          </label>
        ))}
      </fieldset>
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" disabled={busy}>
          {busy ? t("جارٍ الحفظ...") : tf(answer === "approved" ? "سجّل موافقته على {amount}" : "سجّل رفضه لـ {amount}", { amount })}
        </Button>
      </DialogFooter>
    </form>
  );
}
