// Splitting a table's bill, one person at a time: the same amount each, or each his own dishes. Every one but the last pays
// a share, kept for the order on the server; the last one pays what is left, and that makes the one invoice. SPLIT.md in the design repository.
import { useState } from "react";
import { ArrowRight, Check, Printer } from "lucide-react";
import { ApiError } from "@/lib/api";
import { Button, Input, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D, money, qty, readAmount } from "@/lib/format";
import { printDocument, receiptParams } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { Amount } from "@activities/general/modules/pos/components/Amount";
import { type Payment, PaymentPanel } from "@activities/general/modules/pos/components/PaymentPanel";
import { asNotes, changeOf } from "@activities/general/modules/pos/paying";
import { type Order, type OrderLine, ordersApi, type Paid, type Share } from "../ordersApi";
import { byDish, evenly, freeOf, type His, isMany, leftOf, mostPeople, partsOf, priceOf, qtyOf, unitsIn } from "../split";
import { filled, mainButton, plain, useLineWords } from "./orderParts";
import { forgetPress, Pay, pressOf, useOwing } from "./Pay";
import { Shares, useNewest, useShareWords } from "./Shares";
import { Stepper } from "./setupParts";

const PART: Record<number, string> = { 3: "ربعها", 4: "تلتها", 6: "نصها" };
const LEFT: Record<number, string> = { 3: "فاضل ربعها", 4: "فاضل تلتها", 6: "فاضل نصها", 8: "فاضل تلتينها", 9: "فاضل 3 أرباعها" };

/** «الحساب 1,045، اتدفع 261». */
function State({ order }: { order: Order }) {
  const { tf } = useErpText();
  return <>{D(order.already_paid).gt(0) ? tf("الحساب {total}، اتدفع {paid}", { total: plain(order.total), paid: plain(order.already_paid) }) : tf("الحساب {total}", { total: plain(order.total) })}</>;
}

export function Split({ order, title, inSheet, branch, onBack, onPaid, onClose, onChanged }: {
  order: Order; title: string; branch: string; inSheet?: boolean;
  onBack: () => void; onPaid: (paid: Paid) => void; onClose: () => void; onChanged: (lost: boolean) => void;
}) {
  const { t, tf, named } = useErpText();
  const { nth } = useShareWords();
  const { toast } = useToast();
  const owing = useOwing();
  const words = useLineWords();
  const newest = useNewest(branch);
  const [by, setBy] = useState<"amount" | "dish">("amount");
  const [people, setPeople] = useState<number | null>(null);
  const [typed, setTyped] = useState("");
  const [his, setHis] = useState<His>({});
  /** What he pays now, once it is settled; `last` goes through the bill itself. */
  const [now, setNow] = useState<{ amount: string; last: boolean } | null>(null);
  const [payment, setPayment] = useState<Payment | null>(null);

  const left = leftOf(order), most = mostPeople(left);
  const each1 = Math.min(most, people ?? Math.max(1, (order.people ?? order.shares.length + 2) - order.shares.length));
  const even = evenly(left, each1);
  const wants = typed.trim() ? readAmount(typed, 2) : null;
  const dishes = byDish(order, his);
  const share = by === "dish" ? dishes : { amount: typed.trim() ? wants ?? D(0) : even.each, last: (wants ?? even.each).gte(left) };
  const taken = new Set(order.shares.map((s) => s.number));
  const next = nth([...Array(taken.size + 1)].findIndex((_, i) => !taken.has(i + 1)) + 1);
  const said = by !== "amount" || !typed.trim() || wants === null ? null
    : wants.gt(left) ? tf("الباقي {left} بس.", { left: plain(left.toFixed(2)) }) : !wants.isInteger() && !wants.eq(left) ? t("جنيهات صحيحة، والكسور على الأخير.") : null;
  const ready = share.amount.gt(0) && !said;

  const key = pressOf(`${order.id}/share`);
  const mine = order.shares.find((s) => s.id === key);
  const nextOne = () => {
    forgetPress(`${order.id}/share`);
    setNow(null); setPayment(null); setTyped(""); setHis({});
    setPeople(Math.max(1, each1 - 1));
  };
  // His money is in, whether the answer came or was lost on its way and the order says so now.
  if (now && !now.last && mine) return <ShareDone order={order} share={mine} payment={payment} title={inSheet ? undefined : title} onNext={nextOne} />;

  if (now?.last) return <Pay key={order.id} owing={owing.ofOrder(order)} title={title} inSheet={inSheet} branch={branch} back={t("ارجع للتقسيم")} onBack={() => setNow(null)} onPaid={onPaid} onClose={onClose} onChanged={(lost) => { onChanged(lost); }} />;

  if (now) {
    const lines = order.lines.filter((x) => his[x.id] && by === "dish").map((x) => ({ id: x.id, qty: qtyOf(x, his[x.id]) }));
    const save = async (p: Payment) => {
      setPayment(p);
      try {
        newest(await ordersApi.share(order.id, { request_id: key, total: order.total, paid: order.already_paid, amount: now.amount, lines, payments: p.parts.map(({ received: _, ...x }) => x) }));
        return { taken: true as const, id: key };
      } catch (e) {
        onChanged(false);
        if (e instanceof ApiError && e.status === 409) { toast("error", e.message); setNow(null); }
        throw e;
      }
    };
    return (
      <>
        <Back onClick={() => setNow(null)}>{t("ارجع للتقسيم")}</Back>
        <PaymentPanel key={key} held bill={{
          key, warehouseId: branch, total: now.amount, title: inSheet ? undefined : tf("{table}، {who}", { table: title, who: next }),
          lines: lines.length ? lines.map((x) => { const l = order.lines.find((y) => y.id === x.id)!; return { id: x.id, name: words.dish(l), qty: x.qty, amount: D(l.price).times(x.qty).toFixed(2), off: "0" }; })
            : [{ id: key, name: tf("نصيب {who}", { who: next }), qty: "1", amount: now.amount, off: "0" }],
        }} above={<p className="text-muted-foreground">{inSheet && <b className="me-2 text-foreground">{next}</b>}<State order={order} /></p>} save={save} onSaved={() => undefined /* ShareDone says it */} />
      </>
    );
  }

  return (
    <>
      <Back onClick={onBack}>{t("ارجع للطلب")}</Back>
      {!inSheet && <h2 className="text-xl font-bold">{title}</h2>}
      <div className="border-y-2 border-foreground py-2">
        <p className="flex flex-wrap items-baseline justify-between gap-x-3 text-lg font-semibold"><span>{order.shares.length ? t("الباقي") : named("الحساب", "The bill")}</span><span className="num text-4xl font-bold">{plain(left.toFixed(2))}</span></p>
        {order.shares.length > 0 && <p className="text-sm text-muted-foreground"><State order={order} /></p>}
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto">
        <Shares order={order} onNewest={newest} />
        <div role="tablist" aria-label={t("قسّم الحساب")} className="grid shrink-0 grid-cols-2 rounded-xl bg-secondary p-1">
          {([["amount", t("بالمبلغ")], ["dish", t("كل واحد وأصنافه")]] as const).map(([k, name]) => (
            <button key={k} type="button" role="tab" aria-selected={by === k} onClick={() => setBy(k)}
                    className={cn("min-h-11 rounded-lg px-2 font-semibold outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40", by === k ? "bg-card text-primary shadow-sm" : "text-foreground")}>{name}</button>
          ))}
        </div>
        {by === "dish" ? (
          <ul className="divide-y divide-border/70 border-b border-border/70">
            {order.lines.filter((x) => x.state !== "cancelled").map((x) => <Dish key={x.id} line={x} n={his[x.id] ?? 0} onPick={(n) => setHis(({ [x.id]: _, ...rest }) => (n ? { ...rest, [x.id]: n } : rest))} />)}
          </ul>
        ) : (
          <div className="flex flex-col items-start gap-3">
            <h3 className="font-semibold">{order.shares.length ? t("فاضل كام واحد؟") : t("على كام واحد؟")}</h3>
            <Stepper big value={each1} min={1} max={most} onChange={(n) => { setPeople(n); setTyped(""); }} less={t("قلّل")} more={t("زوّد")} label={order.shares.length ? t("فاضل كام واحد؟") : t("على كام واحد؟")} />
            <p className="text-lg font-semibold">{each1 < 2 ? t("الأخير يدفع الباقي كله") : even.end.eq(even.each) ? tf("كل واحد {each}", { each: plain(even.each.toFixed(2)) }) : tf("كل واحد {each}، والأخير {end}", { each: plain(even.each.toFixed(2)), end: plain(even.end.toFixed(2)) })}</p>
            <label className="flex w-full items-center justify-between gap-3"><span>{t("عايز يدفع مبلغ تاني")}</span>
              <Input dir="ltr" inputMode="decimal" className="num h-13 w-36 text-xl font-semibold" placeholder={plain(even.each.toFixed(2))} value={typed} aria-invalid={!!said} onChange={(e) => setTyped(e.target.value)} /></label>
            {said && <p role="alert" className="font-medium text-destructive-ink">{said}</p>}
          </div>
        )}
      </div>
      {by === "dish" && <Because order={order} share={dishes} />}
      <button type="button" disabled={!ready} onClick={() => setNow({ amount: share.amount.toFixed(2), last: share.last })} className={cn(mainButton, filled, "shrink-0", ready && "justify-between")}>
        {ready || by === "amount" ? <><span>{share.last && ready ? t("الأخير يدفع") : tf("{who} يدفع", { who: next })}</span>{ready && <span className="num text-2xl lg:text-3xl">{plain(share.amount.toFixed(2))}</span>}</> : t("اختار أصنافه")}
      </button>
    </>
  );
}

function Back({ onClick, children }: { onClick: () => void; children: string }) {
  return <button type="button" onClick={onClick} className="flex min-h-11 shrink-0 items-center gap-1.5 self-start font-semibold text-primary"><ArrowRight className="size-4.5 ltr:rotate-180" aria-hidden />{children}</button>;
}

/** One dish and how much of it is his: how many, or which part of one that several share. */
function Dish({ line: x, n, onPick }: { line: OrderLine; n: number; onPick: (n: number) => void }) {
  const { t, tf } = useErpText();
  const words = useLineWords();
  const many = isMany(x), free = freeOf(x), parts = partsOf(x);
  const name = words.dish(x);
  const said = [many && tf("{n} في الحساب", { n: qty(x.qty) }), words.under(x.options, x.note), free > 0 && free < unitsIn(x) && (many ? tf("فاضل {n}", { n: free }) : t(LEFT[free] ?? "فاضل جزء منها"))].filter(Boolean).map((s) => `\u2068${s}\u2069`).join(" · ");
  const text = <span className="min-w-0 flex-1 text-start"><b className="block font-semibold wrap-break-word"><bdi>{name}</bdi></b>{said && <small className="block text-sm text-muted-foreground wrap-break-word">{said}</small>}</span>;
  if (!free) return <li className="flex min-h-15 items-center gap-3 px-1 py-2 text-muted-foreground"><Check className="mx-1 size-5 shrink-0 text-success-ink" aria-hidden />{text}<span className="text-sm font-semibold text-success-ink">{t("اتدفعت")}</span></li>;
  return (
    <li>
      <button type="button" aria-pressed={n > 0} onClick={() => onPick(n ? 0 : many ? 1 : free)} className="flex min-h-15 w-full items-center gap-3 rounded-lg px-1 py-2 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:ring-inset">
        <span className={cn("grid size-6.5 shrink-0 place-items-center rounded-md border-2", n ? "border-primary bg-primary text-primary-foreground" : "border-input")} aria-hidden>{n > 0 && <Check className="size-4.5" />}</span>
        {text}<span className="num font-bold">{plain(priceOf(x, n || free).toFixed(2))}</span>
      </button>
      {n > 0 && many && free > 1 && (
        <div className="flex items-center justify-between gap-3 ps-10 pe-1 pb-3"><span>{t("ليه كام منهم؟")}</span><Stepper value={n} min={1} max={free} onChange={onPick} less={t("قلّل")} more={t("زوّد")} label={tf("{name}: ليه كام منهم؟", { name })} /></div>
      )}
      {n > 0 && !many && parts.length > 1 && (
        <div role="group" aria-label={t("ليه قد إيه منها؟")} className="grid grid-cols-4 gap-1.5 ps-10 pe-1 pb-3">
          {parts.map((u) => <button key={u} type="button" aria-pressed={n === u} onClick={() => onPick(u)} className={cn("min-h-11 rounded-lg border px-1 leading-tight font-semibold", n === u ? "border-2 border-primary bg-primary/8 text-primary" : "border-input hover:border-primary/50")}>{u === free ? (u === 12 ? t("كلها") : t("الباقي كله")) : t(PART[u])}</button>)}
        </div>
      )}
    </li>
  );
}

/** Why the amount isn't his dishes' prices: the discount and the VAT in it, or less being left than they come to. */
function Because({ order, share }: { order: Order; share: ReturnType<typeof byDish> }) {
  const { tf } = useErpText();
  if (!share.menu.gt(0)) return null;
  if (share.cut) return <p className="rounded-xl bg-warning-loud px-3.5 py-2.5 text-[15px] text-warning-ink">{tf("أصنافه {his}، بس فاضل على الترابيزة {left}: فيه حد دفع بالمبلغ قبله.", { his: plain(share.dishes.toFixed(2)), left: plain(leftOf(order).toFixed(2)) })}</p>;
  const off = order.discount ? share.menu.times(order.discount.off).div(order.before).toDecimalPlaces(2) : D(0);
  const tax = D(order.tax).gt(0) ? share.amount.minus(share.menu).plus(off) : D(0);
  if (off.isZero() && tax.lte(0)) return null;
  const n = { his: plain(share.menu.toFixed(2)), off: plain(off.toFixed(2)), tax: plain(tax.toFixed(2)) };
  return <p className="text-[15px] text-muted-foreground">{off.isZero() ? tf("أصنافه {his}، وعليهم {tax} ضريبة.", n) : tax.lte(0) ? tf("أصنافه {his}، ناقص {off} خصم.", n) : tf("أصنافه {his}، ناقص {off} خصم، وعليهم {tax} ضريبة.", n)}</p>;
}

/** One person is done. What to hand him is the biggest thing here, then what is left on the table. */
function ShareDone({ order, share, payment, title, onNext }: { order: Order; share: Share; payment: Payment | null; title?: string; onNext: () => void }) {
  const { t, tf, named } = useErpText();
  const words = useShareWords();
  const change = payment ? changeOf(payment.parts) : D(0);
  const got = payment?.parts.reduce((s, p) => s.plus(p.received ?? p.amount), D(0)) ?? D(0);
  return (
    <div role="status" className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto">
      {title && <h2 className="text-xl font-bold">{title}</h2>}
      <p className="flex flex-wrap items-center gap-2 text-lg font-bold text-success-ink"><Check className="size-5.5" aria-hidden />{words.paid(share)}</p>
      <div className="border-y-2 border-foreground py-4">
        <p className="text-lg font-semibold">{change.gt(0) ? t("ادّي العميل") : t("المبلغ كامل")}</p>
        <Amount v={change.gt(0) ? change : D(share.amount)} className="text-6xl leading-tight" />
        {change.gt(0) && <p className="text-xl"><span className="num">{asNotes(change)}</span></p>}
      </div>
      {change.gt(0) && <p className="text-muted-foreground">{tf("استلمت {got} · المطلوب {total}", { got: money(got), total: money(share.amount) })}</p>}
      <p className="text-lg">{tf("باقي على الترابيزة {left}", { left: plain(leftOf(order).toFixed(2)) })}</p>
      <div className="mt-auto flex flex-col gap-2 pt-1">
        <Button type="button" variant="outline" className="h-12 text-base" onClick={() => void printDocument(`/restaurant/orders/${order.id}/shares/${share.id}/receipt`, receiptParams())}><Printer className="size-5" aria-hidden />{t("اطبع إيصال باللي دفعه")}</Button>
        <button type="button" className={cn(mainButton, filled)} onClick={onNext}>{named("اللي بعده", "The next guest")}</button>
      </div>
    </div>
  );
}
