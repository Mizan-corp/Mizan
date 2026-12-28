import { type FormEvent, type ReactNode, useEffect, useId, useState } from "react";
import { PLANS } from "@app/lib/format";
import { actions, type PaymentQuote, useAction, usePaymentQuote, useSetupState, type WorkspaceDetail } from "@app/lib/data";
import { cairoDay, date, errorText, exactMoney, planLabel } from "@app/lib/format";
import { Button, ErrorNote, Field, Input, Modal, ModalActions, Segmented, Select } from "@app/ui";
import { useConfirmed } from "@app/Confirmed";

const SETUP_ONLY = "setup";
const PAID_PLANS = Object.keys(PLANS).filter((p) => p !== "trial");
/** How far back a payment can be recorded, as the API allows (payments.py). */
const RECORD_WITHIN_DAYS = 90;

function Group({ label, children }: { label: string; children: ReactNode }) {
  const id = useId();
  return (
    <div role="group" aria-labelledby={id}>
      <div id={id} className="mb-1.5 text-[13px] font-semibold text-ink">
        {label}
      </div>
      {children}
    </div>
  );
}

/** When the plan would run, in words: read before anything is recorded. */
export function runsWhen(q: PaymentQuote): string {
  const [plan, current] = [planLabel(q.plan), planLabel(q.current_plan)];
  const end = date(q.period_end);
  if (q.kind === "renewal") return `${plan} from ${date(q.period_start)}, when the current period ends, to ${end}.`;
  if (q.kind === "downgrade") return `${current} stays until ${date(q.period_start)}, then ${plan} to ${end}.`;
  const credit = q.credit_days ? ` That includes ${q.credit_days} extra ${q.credit_days === 1 ? "day" : "days"} for what's left of ${current} (${exactMoney(q.credit_egp)}).` : "";
  return `${plan} from today to ${end}.${credit}`;
}

/** What changes only a moment after the last key, so the quote isn't asked for at every digit. */
function useSettled<T>(value: T, ms = 300): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}

/**
 * A payment that arrived by agreement (InstaPay, wallet, transfer, cash). It makes the invoice an online payment
 * would have made: the owner sees it, gets the receipt, and the plan runs to the date shown here.
 */
export function RecordPaymentDialog({ d, onClose }: { d: WorkspaceDetail; onClose: () => void }) {
  const w = d.workspace;
  const [key] = useState(() => crypto.randomUUID());
  const [paidFor, setPaidFor] = useState(w.plan === "trial" ? PAID_PLANS[0] : w.plan);
  const [term, setTerm] = useState<"1" | "12" | "other">("1");
  const [otherMonths, setOtherMonths] = useState("3");
  const [typedAmount, setTypedAmount] = useState<string | null>(null); // null: the list price
  const [setup, setSetup] = useState<"none" | "paid" | "free">("none");
  const [typedSetup, setTypedSetup] = useState<string | null>(null);
  const [freeReason, setFreeReason] = useState("");
  const [method, setMethod] = useState("");
  const [reference, setReference] = useState("");
  const [receivedOn, setReceivedOn] = useState(cairoDay());
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const plan = paidFor === SETUP_ONLY ? null : paidFor;
  const setupPart = plan ? setup : "paid";
  const months = term === "other" ? Math.trunc(Number(otherMonths)) : Number(term);
  const monthsOk = months >= 1 && months <= 36;

  const list = usePaymentQuote(w.id, plan && monthsOk ? { plan, months } : null);
  const listPrice = list.data?.list_price_egp ?? null;
  const amountText = typedAmount ?? (listPrice == null ? "" : String(listPrice));
  const amount = plan ? Number(amountText) || 0 : 0;
  const settled = useSettled(amount);
  const quote = usePaymentQuote(w.id, plan && monthsOk && settled > 0 ? { plan, months, amount: settled } : null);

  const setupState = useSetupState(w.id).data?.setup;
  const setupText = typedSetup ?? (setupState ? String(setupState.price_egp) : "");
  const setupAmount = setupPart === "paid" ? Number(setupText) || 0 : 0;
  const total = amount + setupAmount;

  const record = useAction(actions.recordPayment, {
    success: (v, r) => {
      if (r.receipt_emailed === null) return `Already recorded as ${r.ref}: nothing was added`;
      const what = v.plan ? `${planLabel(v.plan)} until ${date(r.period_end)}` : "setup";
      return `${exactMoney(r.amount_egp)} recorded: ${what}. ${r.receipt_emailed ? "The receipt is on its way to the owner." : "No receipt was emailed: download it from the invoice."}`;
    },
  });
  const { confirmed, prompt } = useConfirmed();

  const choosePlan = (p: string) => {
    setPaidFor(p);
    setTypedAmount(null);
  };
  const chooseTerm = (t: typeof term) => {
    setTerm(t);
    setTypedAmount(null);
  };

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const body = {
      key,
      ...(plan ? { plan, months, amount_egp: amount } : {}),
      ...(setupPart === "none" ? {} : { setup: setupPart === "free" ? { amount_egp: 0, reason: freeReason.trim() } : { amount_egp: setupAmount } }),
      method,
      reference: reference.trim() || undefined,
      received_on: receivedOn,
      note: note.trim() || undefined,
    };
    confirmed((proof) => record.mutateAsync({ id: w.id, ...body, ...proof }), `You're recording ${exactMoney(total)} for \u2068${w.name}\u2069.`).then(onClose, (err) =>
      setError(errorText(err)),
    );
  }

  const owner = d.owner_account;
  const receipt = !owner
    ? "This workspace has no owner account, so nobody gets the receipt."
    : owner.email && owner.email_verified
      ? `The owner sees the invoice in their panel and gets the receipt at ${owner.email}.`
      : "The owner sees the invoice in their panel. No receipt is emailed: they haven't verified an address.";

  return (
    <>
      <Modal open onClose={onClose} wide title="Record a payment" description={<><span className="bidi">{w.name}</span> · only after you've seen the money arrive.</>}>
        <form onSubmit={submit} className="grid gap-4">
          <Group label="What they paid for">
            <Segmented value={paidFor} onChange={choosePlan} items={[...PAID_PLANS.map((p) => ({ value: p, label: planLabel(p) })), { value: SETUP_ONLY, label: "Setup only" }]} />
          </Group>
          {plan && (
            <>
              <div className="flex flex-wrap items-end gap-x-3 gap-y-4">
                <Group label="For how long">
                  <Segmented value={term} onChange={chooseTerm} items={[{ value: "1", label: "1 month" }, { value: "12", label: "1 year" }, { value: "other", label: "Other" }]} />
                </Group>
                {term === "other" && (
                  <label className="flex items-center gap-2 text-[13px] text-mute">
                    <Input
                      type="number" required min={1} max={36} step={1} className="data w-20" aria-label="Months"
                      value={otherMonths} onChange={(e) => { setOtherMonths(e.target.value); setTypedAmount(null); }}
                    />
                    months
                  </label>
                )}
              </div>
              <Field
                label="Paid for the plan (EGP)"
                hint={
                  list.isError ? <span className="text-bad">{errorText(list.error)}</span>
                    : !list.data ? "Looking up the price…"
                      : listPrice == null ? "Sold by agreement: type what they paid."
                        : amount === listPrice ? "The list price."
                          : <>The list price is {exactMoney(listPrice)}. <button type="button" className="font-semibold text-ox hover:underline" onClick={() => setTypedAmount(null)}>Use it</button></>
                }
              >
                <Input type="number" required min={1} max={1_000_000} step="0.01" inputMode="decimal" className="data" value={amountText} onChange={(e) => setTypedAmount(e.target.value)} />
              </Field>
              <Group label="Setup by our team">
                <Segmented value={setup} onChange={setSetup} items={[{ value: "none", label: "Not in this payment" }, { value: "paid", label: "Paid" }, { value: "free", label: "Free" }]} />
                {setupState?.already && <p className="mt-1.5 text-xs text-warn">Setup is already on an earlier invoice of this workspace.</p>}
              </Group>
            </>
          )}
          {setupPart === "paid" && (
            <Field label="Paid for setup (EGP)" hint={setupState && `The list price is ${exactMoney(setupState.price_egp)}.`}>
              <Input type="number" required min={1} max={1_000_000} step="0.01" inputMode="decimal" className="data" value={setupText} onChange={(e) => setTypedSetup(e.target.value)} />
            </Field>
          )}
          {setupPart === "free" && (
            <Field
              label="Why it's free"
              hint={<>{setupState?.first_shops_free != null && `${setupState.free_used} of the ${setupState.first_shops_free} free setups are used. `}The owner sees “free”, not the reason.</>}
            >
              <Input required maxLength={300} value={freeReason} onChange={(e) => setFreeReason(e.target.value)} />
            </Field>
          )}
          <div className="grid items-start gap-4 border-t border-line-soft pt-4 sm:grid-cols-3">
            <Field label="How it was paid">
              <Select required value={method} onChange={(e) => setMethod(e.target.value)}>
                <option value="" disabled>Choose</option>
                <option value="instapay">InstaPay</option>
                <option value="wallet">Mobile wallet</option>
                <option value="bank_transfer">Bank transfer</option>
                <option value="cash">Cash</option>
              </Select>
            </Field>
            <Field label={method === "cash" ? "Reference (optional)" : "Reference"} hint={method === "cash" ? undefined : "From the transfer."}>
              <Input required={method !== "cash"} maxLength={128} value={reference} onChange={(e) => setReference(e.target.value)} />
            </Field>
            <Field label="Date received">
              <Input type="date" required min={cairoDay(-RECORD_WITHIN_DAYS)} max={cairoDay()} value={receivedOn} onChange={(e) => setReceivedOn(e.target.value)} />
            </Field>
          </div>
          <Field label="Note (optional)" hint="Only our team sees it.">
            <Input maxLength={500} className="bidi" value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          <div className="rounded-lg bg-paper px-4 py-3 text-[13px] text-ink-2" aria-live="polite">
            <div className="flex items-baseline justify-between gap-3">
              <span>Total received</span>
              <span className="data text-lg font-bold whitespace-nowrap text-ink">{exactMoney(total)}</span>
            </div>
            <p className="mt-1.5">{!plan ? "The plan and its dates stay as they are." : quote.data && settled === amount ? runsWhen(quote.data) : quote.isError ? errorText(quote.error) : "…"}</p>
            <p className="mt-1.5">{receipt}</p>
          </div>
          {error && <ErrorNote>{error}</ErrorNote>}
          <ModalActions>
            <Button variant="ghost" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" busy={record.isPending} disabled={total <= 0 || (!!plan && (!quote.data || settled !== amount))}>
              Record {exactMoney(total)}
            </Button>
          </ModalActions>
        </form>
      </Modal>
      {prompt}
    </>
  );
}
