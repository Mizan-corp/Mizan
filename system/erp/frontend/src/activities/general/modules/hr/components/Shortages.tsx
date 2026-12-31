// The shortages of the month's cashiers' shifts, on the payroll page: each is deducted, part of it or not at all, by whoever
// prepares the payroll. What nobody decided is deducted from nobody, and comes up again with the next month (services/shortages.py).
import { Fragment, type ReactNode, useState } from "react";
import { D, date as fmtDate, readAmount } from "@/lib/format";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { moneyIn } from "@app/lib/currency";
import { Button, ErrorBox, Modal, Spinner } from "@/components/ui";
import { type Held, heldSays } from "../held";
import { monthName, nextMonth, WEEKDAYS, WEEKDAYS_EN } from "../lib";
import { type Say, useText } from "../strings";

export interface Shortage {
  shift_id: string; employee_id: string; name: string;
  /** The day it was opened; at what time, when its cashier opened another that day; the branch, in a shop with several. */
  on: string; at: string | null; branch: string | null;
  /** The shortage: as it is, or as it was decided about. */
  amount: string;
  state: "undecided" | "deducted" | "kept" | "back";
  deducted: string;
  /** What goes back with this month's salary, of what was deducted in `taken_in`. */
  back: string; taken_in: string | null;
  /** What had been decided about it before it changed. */
  was: { amount: string; deducted: string } | null;
  /** The rest of it was asked about in a month approved since: this is what a sale that arrived late added. */
  added: boolean;
  /** What this month's pay doesn't cover of what is `deducted`: the next month asks about it. */
  uncovered: string;
  /** Then: lateness and the other deductions, taken before it, and the advances after it that wait for the next month. */
  others: string; carried: string;
  /** Of an undecided one: how much of it an approved month's pay didn't cover. */
  left_of: { month: string; amount: string } | null;
  decided_by: string | null; decided_on: string | null;
  /** The shift of whoever is asking: someone else decides. */
  own: boolean;
  /** Some of the shift's cash was in the name of whoever is asking: the owner decides. */
  named: boolean;
  /** `new`: some of it became a shortage after what was decided last, so the line asks for it too. */
  held: Held & { new: boolean } | null;
}
export interface Decision { shift_id: string; amount: string; shortage: string }

export const SHORTAGES = "shift-shortages";

/** «السبت 7 نوفمبر، 4:00 م، فرع المعادي», as its slip says it (services/shift_words.py). */
export function shiftOf(s: Pick<Shortage, "on" | "at" | "branch">, L: Say): string {
  const [, month, day] = s.on.split("-").map(Number), weekday = (new Date(`${s.on}T12:00:00Z`).getUTCDay() + 6) % 7;
  const said = [L(`${WEEKDAYS[weekday]} ${day} ${monthName(month!, false)}`, `${WEEKDAYS_EN[weekday]!.slice(0, 3)} ${day} ${monthName(month!, true).slice(0, 3)}`)];
  if (s.at) {
    const hour = Number(s.at.slice(0, 2));
    said.push(`${hour % 12 || 12}:${s.at.slice(3)} ${hour < 12 ? L("ص", "AM") : L("م", "PM")}`);
  }
  if (s.branch) said.push(`\u2068${s.branch}\u2069`);
  return said.join(L("، ", ", "));
}
const nameOf = (s: Shortage, L: Say) => L(`عجز وردية ${shiftOf(s, L)}`, `Shortage, shift of ${shiftOf(s, L)}`);

/** Those nobody decided yet: how many shifts, in words, and their sum. */
export function undecided(items: Shortage[], cur: string) {
  const left = items.filter((s) => s.state === "undecided"), n = left.length;
  return { n, sum: moneyIn(left.reduce((sum, s) => sum.plus(D(s.amount)), D(0)), cur), shifts: n === 1 ? "وردية" : n === 2 ? "ورديتين" : n < 11 ? `${n} ورديات` : `${n} وردية` };
}

export function Shortages({ items, busy, cur, month, error, onDecide }: {
  items: Shortage[]; busy: boolean; cur: string; month: string; error: Error | null; onDecide: (d: Decision, done: () => void) => void;
}) {
  const { L, en } = useText();
  const [changing, setChanging] = useState<string | null>(null);
  const [asking, setAsking] = useState<{ of: Shortage; amount: string } | null>(null);
  const left = undecided(items.filter((s) => !s.own && !s.named), cur), title = L("عجز الورديات", "Shift shortages");
  const money = (v: string) => moneyIn(v, cur), named = (m: string) => monthName(Number(m.slice(5)), en);
  const decided = (s: Shortage) => L(`قرار ${s.decided_by ?? "حد مابقاش هنا"}، ${fmtDate(s.decided_on)}.`, `Decided by ${s.decided_by ? `\u2068${s.decided_by}\u2069` : "someone no longer here"}, ${fmtDate(s.decided_on)}.`);
  const typed = asking && readAmount(asking.amount, 2), most = Number(asking?.of.amount ?? 0);
  const wrong = !asking || !typed?.gt(0) || !!amountProblem(asking.amount, { max: most });
  const rest = D(asking?.of.amount ?? 0).minus(typed ?? 0);
  const close = () => { setAsking(null); setChanging(null); };

  function says(s: Shortage): ReactNode {
    if (s.state === "back") {
      return L(`اتخصم ${money(s.deducted)} في ${named(s.taken_in ?? month)}، وبعدين دفعة من الوردية طلعت ما اتاخدتش. راجع له ${money(s.back)} مع مرتب ${named(month)}.`,
        `${money(s.deducted)} was deducted in ${named(s.taken_in ?? month)}, then a payment of that shift turned out never taken. ${money(s.back)} goes back to them with ${named(month)}'s salary.`);
    }
    if (s.state === "kept") return `${L("مش هيتخصم.", "Won't be deducted.")} ${decided(s)}`;
    if (s.state === "deducted") {
      const rest = D(s.amount).minus(D(s.deducted)), beyond = D(s.uncovered), taken = D(s.deducted).minus(beyond);
      if (beyond.gt(0)) {
        const of = named(month), left = moneyIn(beyond, cur), next = named(nextMonth(month));
        const said = taken.isZero() ? L(`مرتب ${of} مش هيكفّي، فمش هيتخصم منه حاجة، وهتلاقي ${left} مع ${next}.`, `${of}'s salary won't cover it, so nothing will be deducted. You'll find ${left} in ${next}.`)
          : L(`مرتب ${of} مش هيكفّي: هيتخصم ${moneyIn(taken, cur)}، وهتلاقي الباقي ${left} مع ${next}.`, `${of}'s salary won't cover it: ${moneyIn(taken, cur)} will be deducted, and you'll find the other ${left} in ${next}.`);
        const more = [!rest.isZero() && L(`و${moneyIn(rest, cur)} مش هيتخصم خالص.`, `${moneyIn(rest, cur)} won't be deducted at all.`),
          D(s.others).gt(0) && L(`الخصومات التانية، ${money(s.others)}، بتتاخد الأول.`, `The other deductions, ${money(s.others)}, are taken first.`),
          D(s.carried).gt(0) && L(`السلف بتتاخد بعده، فـ ${money(s.carried)} منها هتترحّل ل${next}.`, `Advances are taken after it, so ${money(s.carried)} of them carries over to ${next}.`)];
        return [said, ...more.filter(Boolean), decided(s)].join(" ");
      }
      return `${rest.isZero() ? L("هيتخصم كله.", "All of it will be deducted.")
        : L(`هيتخصم منه ${money(s.deducted)}، والباقي ${moneyIn(rest, cur)} مش هيتخصم.`, `${money(s.deducted)} will be deducted, the other ${moneyIn(rest, cur)} won't.`)} ${decided(s)}`;
    }
    // What the owner made a shortage is said on its own line, with whose name it was in.
    const late = s.held?.new ? "" : L("وصلت فاتورة كاش اتباعت قبل القفل", "a cash sale made before the closing arrived");
    if (s.was) {
      const part = D(s.was.deducted), before = part.isZero() ? L("واتقرر مايتخصمش", "and set not to be deducted")
        : part.eq(D(s.was.amount)) ? L("واتقرر يتخصم", "and set to be deducted") : L(`واتقرر يتخصم منه ${money(s.was.deducted)}`, `with ${money(s.was.deducted)} set to be deducted`);
      const why = s.held?.new ? L("اتغيّر", "it changed") : D(s.amount).gt(D(s.was.amount)) ? late : L("دفعة من الوردية طلعت ما اتاخدتش", "a payment of the shift turned out never taken");
      return L(`كان ${money(s.was.amount)} ${before}، وبعدين ${why}. قرّر فيه تاني.`, `It was ${money(s.was.amount)} ${before}, then ${why}. Decide again.`);
    }
    if (s.left_of) {
      const of = named(s.left_of.month), part = money(s.left_of.amount);
      return D(s.left_of.amount).eq(D(s.amount)) ? L(`مرتب ${of} ما كفّاش المبلغ ده.`, `${of}'s salary didn't cover this amount.`)
        : L(`مرتب ${of} ما كفّاش ${part} منه، والباقي زاد بعدها${late && `: ${late}`}.`, `${of}'s salary didn't cover ${part} of it. The rest was added later${late && `: ${late}`}.`);
    }
    return s.added ? L(`ده اللي زاد على عجزها بعد ما مرتباتها اتعتمدت${late && `: ${late}`}.`, `This was added after that month's pay was approved${late && `: ${late}`}.`) : null;
  }

  return (
    <section id={SHORTAGES} tabIndex={-1} aria-label={title} className="mt-4 scroll-mt-20 rounded-xl border border-line p-3 text-sm outline-none">
      <p className="font-semibold">
        {title}
        {left.n > 0 && <span className="font-normal text-muted">{L(`، ${left.n === 1 ? "وردية واحدة" : left.shifts} بـ ${left.sum} ${left.n === 1 ? "مستنية" : "مستنيين"} قرارك`, `, ${left.n} waiting for your decision: ${left.sum}`)}</span>}
      </p>
      <ul className="mt-2 divide-y divide-line border-t border-line">
        {items.map((s) => {
          const about = `${nameOf(s, L)}${L("، ", ", ")}${s.name}`, open = s.state === "undecided" || changing === s.shift_id, then = says(s);
          const waits = s.state !== "undecided" ? null : s.own ? L("ده عجزك إنت، فحد تاني اللي يقرر فيه.", "This shortage is yours, so someone else decides.")
            : s.named && L("جزء من فلوس الوردية دي كان مكتوب معاك، فصاحب المحل هو اللي يقرر في عجزها.", "Part of this shift's cash was written as with you, so the owner decides about its shortage.");
          return (
            <li key={`${s.shift_id}${s.state === "back"}`} className="grid items-center gap-x-4 gap-y-1.5 py-2.5 last:pb-0 md:grid-cols-[minmax(0,1fr)_auto]">
              <span className="flex min-w-0 flex-wrap gap-x-4">
                <strong className="font-semibold"><bdi>{s.name}</bdi></strong>
                <span>{nameOf(s, L)}: <span className="whitespace-nowrap">{money(s.amount)}</span></span>
                {then && <span className={`basis-full text-[13px] ${s.was ? "text-warning-ink" : "text-muted"}`}>{then}</span>}
                {s.held && heldSays(s.held, L).map((pieces, n) => (
                  <span key={n} className="basis-full text-[13px]">{pieces.map((piece, i) => <Fragment key={i}>{i % 2 ? <span className="inline-block max-w-full">{piece}</span> : piece}</Fragment>)}</span>
                ))}
                {waits && <span className="basis-full text-[13px] text-muted">{waits}</span>}
              </span>
              {s.state !== "back" && !s.own && !s.named && (
                <span className="flex gap-2 max-md:grid max-md:grid-cols-2 max-md:[&_button]:h-11">
                  {open ? (
                    <>
                      <Button type="button" variant="outline" size="sm" disabled={busy} aria-label={L(`اخصم ${about}`, `Deduct: ${about}`)}
                              onClick={() => setAsking({ of: s, amount: D(s.state === "deducted" ? s.deducted : s.amount).toFixed(2) })}>{L("اخصمه", "Deduct")}</Button>
                      <Button type="button" variant="outline" size="sm" disabled={busy || s.state === "kept"} aria-label={L(`ماتخصمش ${about}`, `Don't deduct: ${about}`)}
                              onClick={() => onDecide({ shift_id: s.shift_id, amount: "0", shortage: s.amount }, close)}>{L("ماتخصمهوش", "Don't deduct")}</Button>
                    </>
                  ) : (
                    <Button type="button" variant="outline" size="sm" disabled={busy} aria-label={L(`غيّر قرار ${about}`, `Change: ${about}`)} onClick={() => setChanging(s.shift_id)}>{L("غيّر", "Change")}</Button>
                  )}
                </span>
              )}
            </li>
          );
        })}
      </ul>
      <Modal open={!!asking} onClose={() => !busy && close()} title={asking ? nameOf(asking.of, L) : ""}>
        {asking && (
          <form noValidate className="flex flex-col gap-4 max-md:[&_button]:h-11 max-md:[&_input]:h-11" onSubmit={(e) => {
            e.preventDefault();
            if (!wrong && !busy) onDecide({ shift_id: asking.of.shift_id, amount: typed!.toFixed(2), shortage: asking.of.amount }, close);
          }}>
            <p className="text-sm"><bdi>{asking.of.name}</bdi>{L("، ", ", ")}{money(asking.of.amount)}</p>
            <div>
              <label htmlFor="shortage-amount" className="mb-1 block text-xs font-semibold text-muted">{L(`هيتخصم من مرتب ${named(month)}`, `Deduct from ${named(month)}'s salary`)} ({cur})</label>
              <AmountInput id="shortage-amount" autoFocus positive max={most} value={asking.amount} onChange={(amount) => setAsking({ ...asking, amount })}
                note={!wrong && rest.gt(0) ? L(`الباقي ${moneyIn(rest, cur)} مش هيتخصم.`, `The other ${moneyIn(rest, cur)} won't be deducted.`) : null} />
            </div>
            {error && <ErrorBox message={error.message} />}
            <div className="flex gap-2">
              <Button type="submit" disabled={wrong || busy}>{busy ? <Spinner /> : wrong ? L("اخصمه", "Deduct") : L(`اخصم ${moneyIn(typed!, cur)}`, `Deduct ${moneyIn(typed!, cur)}`)}</Button>
              <Button type="button" variant="outline" disabled={busy} onClick={close}>{L("رجوع", "Back")}</Button>
            </div>
          </form>
        )}
      </Modal>
    </section>
  );
}

/** Before the approval, which goes on all the same: who gets nothing because of what is deducted for their shifts. */
export function PaidNothing({ names, month }: { names: string[]; month: string }) {
  const { L, en } = useText(), of = monthName(Number(month.slice(5)), en);
  if (!names.length) return null;
  const who = names.map((n) => `\u2068${n}\u2069`).join(L("، ", ", "));
  return <p role="status" className="mb-3 text-sm font-semibold">{L(`${who}: مفيش حاجة هتتقبض في ${of} بسبب عجز الورديات.`, `${who}: nothing to be paid in ${of}, because of shift shortages.`)}</p>;
}

/** Before the approval: what nobody decided, and where it is. */
export function StillUndecided({ items, cur, month }: { items: Shortage[]; cur: string; month: string }) {
  const { L, en } = useText();
  const left = undecided(items, cur), of = (m: string) => monthName(Number(m.slice(5)), en);
  if (!left.n) return null;
  const go = () => { const at = document.getElementById(SHORTAGES); at?.scrollIntoView?.({ block: "center" }); at?.focus({ preventScroll: true }); };
  return (
    <p role="status" className="mb-3 text-sm">
      <button type="button" className="font-semibold underline underline-offset-4 max-md:py-2" onClick={go}>
        {L(`عجز ${left.shifts} لسه من غير قرار`, left.n === 1 ? "1 shift shortage is still undecided" : `${left.n} shift shortages are still undecided`)}
      </button>
      {L(`، بـ ${left.sum}. مش هيتخصم مع ${of(month)}، وهتلاقيه مع ${of(nextMonth(month))}.`,
        `, ${left.sum}. ${left.n === 1 ? "It won't" : "They won't"} be deducted in ${of(month)}, and you'll find ${left.n === 1 ? "it" : "them"} in ${of(nextMonth(month))}.`)}
    </p>
  );
}
