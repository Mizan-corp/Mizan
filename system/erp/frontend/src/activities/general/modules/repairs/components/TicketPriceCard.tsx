import { AmountInput } from "@app/components/AmountInput";
import { useState } from "react";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Textarea } from "@/components/kit/textarea";
import { useAuth } from "@/stores/auth";
import { writeWhen, type Stage } from "@app/framework/stages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { PriceAnswer, RepairsClient, Ticket, TicketPrice } from "../api";
import { isClosed, PRICE_STATE, priceText, type Step, typedAmount, TOUCH } from "../ticketView";

const VIA: Record<NonNullable<TicketPrice["answered_via"]>, string> = {
  counter: "في المحل",
  phone: "بالتليفون أو واتساب",
  site: "من صفحة التتبع",
};

/** The repair's one total price and the customer's answer to it. An answer is for the exact price on the
 * screen: a changed one asks the customer again, and the ones before it stay listed. */
export default function TicketPriceCard({ ticket, prices, stages, next, api, onChanged }: {
  ticket: Ticket; prices: TicketPrice[]; stages: Stage[]; next: Step | null; api: RepairsClient; onChanged: () => void;
}) {
  const can = useAuth((s) => s.can);
  const lang = useUILang();
  const [pricing, setPricing] = useState(false);
  const [answer, setAnswer] = useState<PriceAnswer | null>(null);
  const price = ticket.price ?? null;
  const open = !isClosed(ticket, stages);
  const facts = (p: TicketPrice) => [
    tf("اتحدد {when}", { when: writeWhen(p.set_at, lang, "short") }) + (p.set_by ? ` · ${p.set_by}` : ""),
    p.answered_via && `${t(PRICE_STATE[p.state].label)} ${t(VIA[p.answered_via])} · ${writeWhen(p.answered_at, lang, "short")}`
      + (p.answered_by ? ` · ${tf("سجّلها {name}", { name: p.answered_by })}` : ""),
  ].filter(Boolean) as string[];
  return (
    <div className="flex flex-col gap-3 text-sm">
      {price ? (
        <div className="flex flex-col gap-1.5">
          <div className="flex flex-wrap items-center gap-2">
            <bdi className="text-xl font-semibold">{priceText(price, lang)}</bdi>
            <Badge variant={PRICE_STATE[price.state].tone}>{t(PRICE_STATE[price.state].label)}</Badge>
          </div>
          {price.note && <p className="m-0"><bdi>{price.note}</bdi></p>}
          {facts(price).map((line) => <p key={line} className="m-0 text-xs text-muted-foreground">{line}</p>)}
        </div>
      ) : (
        <p className="m-0 text-muted-foreground">{t("لسه مفيش سعر للإصلاح.")}</p>
      )}
      {open && (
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
                <bdi className="font-medium">{priceText(p, lang)}</bdi> · {t(p.state === "asked" ? "اتغيّر قبل رد العميل" : PRICE_STATE[p.state].label)}
                {p.note && <> · <bdi>{p.note}</bdi></>}
                {facts(p).map((line) => <div key={line} className="text-muted-foreground">{line}</div>)}
              </li>
            ))}
          </ul>
        </details>
      )}
      <PriceDialog open={pricing} ticket={ticket} api={api} onClose={() => setPricing(false)} onChanged={onChanged} />
      <AnswerDialog answer={answer} ticket={ticket} api={api} onClose={() => setAnswer(null)} onChanged={onChanged} />
    </div>
  );
}

/** Give the repair a price, or another one. */
export function PriceDialog({ open, ticket, api, onClose, onChanged }: {
  open: boolean; ticket: Ticket; api: RepairsClient; onClose: () => void; onChanged: () => void;
}) {
  const lang = useUILang();
  return (
    <Dialog open={open} onOpenChange={(next) => !next && onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        <PriceForm ticket={ticket} api={api} onClose={onClose} onChanged={onChanged} />
      </DialogContent>
    </Dialog>
  );
}

function PriceForm({ ticket, api, onClose, onChanged }: { ticket: Ticket; api: RepairsClient; onClose: () => void; onChanged: () => void }) {
  const lang = useUILang();
  const price = ticket.price;
  const [typed, setTyped] = useState(price?.amount.replace(/\.00$/, "") ?? "");
  const [note, setNote] = useState(price?.note ?? "");
  // A note to the customer from before this price may name another amount beside it.
  const [clear, setClear] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const amount = typedAmount(typed);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!amount || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.setPrice(ticket.id, { amount, note: note.trim() || null, clear_public_note: !!ticket.public_note && clear });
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
        <DialogTitle>{t("سعر الإصلاح")}</DialogTitle>
        <DialogDescription className="text-start">{t("سعر واحد للإصلاح كله. العميل بيوافق على المبلغ ده بالظبط.")}</DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-price">{t("المبلغ")}</label>
        <AmountInput id="repair-price" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" positive value={typed} onChange={setTyped}
          note={!typed.trim() && t("اكتب المبلغ عشان تقدر تحفظ.")} />
      </div>
      <label className="flex flex-col gap-1.5 text-sm" htmlFor="repair-price-note">
        <span>{t("بيشمل إيه (اختياري، العميل بيشوفه)")}</span>
        <Textarea id="repair-price-note" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} placeholder={t("مثال: تغيير الشاشة")} />
      </label>
      {ticket.public_note && (
        <label className="repairs-choice" data-selected={clear ? "true" : "false"}>
          <input type="checkbox" checked={clear} onChange={(e) => setClear(e.target.checked)} />
          <span>{t("شيل الملاحظة القديمة اللي العميل بيشوفها:")} <bdi>{ticket.public_note}</bdi></span>
        </label>
      )}
      {price?.state === "approved" && (
        <p className="m-0 text-sm text-warning-ink">
          {tf("العميل وافق على {amount}. لو غيّرت المبلغ أو اللي بيشمله، موافقته دي بتسقط ولازم تسأله تاني.", { amount: priceText(price, lang) })}
        </p>
      )}
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" disabled={!amount || busy}>{t(busy ? "جارٍ الحفظ..." : "احفظ السعر")}</Button>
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
