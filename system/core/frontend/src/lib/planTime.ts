/** A workspace's plan over time, from its billing invoices (platform/billing/services/payments.py). */

export interface PeriodInvoice {
  plan: string;
  status: string;
  method: string;
  period_start: string | null;
  period_end: string | null;
}

export interface PlanSpan {
  plan: string;
  /** Given without a payment ("complimentary until ..."). */
  free: boolean;
  until: string;
}

export const COMPLIMENTARY = "complimentary";

/**
 * The plan running now and the ones already arranged after it, in order. One end date isn't enough: a free
 * bigger plan gives the paid one back when it ends, and a smaller plan paid ahead starts when the current ends.
 * The rule is the server's (apply_due_plan_changes): of the periods running, the latest to start.
 */
export function planSpans(invoices: PeriodInvoice[], now: number = Date.now()): PlanSpan[] {
  const periods = invoices
    .filter((i) => i.status === "paid" && i.period_start && i.period_end)
    .map((i) => ({ plan: i.plan, free: i.method === COMPLIMENTARY, until: i.period_end!, start: Date.parse(i.period_start!), end: Date.parse(i.period_end!) }))
    .filter((p) => p.end > now && p.end > p.start);
  const spans: PlanSpan[] = [];
  let at = now;
  for (;;) {
    const running = periods.filter((p) => p.start <= at && p.end > at).sort((a, b) => b.start - a.start)[0];
    if (!running) return spans;
    const next = Math.min(...periods.filter((p) => p.start > at && p.start < running.end).map((p) => p.start), running.end);
    const until = next === running.end ? running.until : new Date(next).toISOString();
    const last = spans[spans.length - 1];
    if (last && last.plan === running.plan && last.free === running.free) last.until = until;
    else spans.push({ plan: running.plan, free: running.free, until });
    at = next;
  }
}
