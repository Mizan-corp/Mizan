// Finance: the screens' rules that aren't drawing (tested in __tests__/lib.test.ts). They mirror the
// server's (routes/expenses.py, services/expenses.py): the server decides again.

export type ExpenseStatus = "draft" | "approved" | "rejected" | "cancelled";
export type RecurringInterval = "weekly" | "monthly" | "yearly";

export const EXPENSE_STATUS: Record<ExpenseStatus, { label: string; tone: "success" | "warning" | "danger" | "muted" }> = {
  draft: { label: "مسودة بانتظار الاعتماد", tone: "warning" },
  approved: { label: "معتمد ومصروف", tone: "success" }, // salaries can be approved before they are paid: expenseStatus
  rejected: { label: "مرفوض", tone: "danger" },
  cancelled: { label: "ملغى (أُعيد المبلغ)", tone: "muted" },
};

/** What the list says of an expense. A month's salaries are approved first and paid later, from a safe or a wallet: until
 *  then no money left, and none came back when they were reopened. Salaries of 0 (all of it taken in advance) have none to pay. */
export function expenseStatus(e: { status: ExpenseStatus; amount?: string | number; payment_method?: string | null; safe_id?: string | null; wallet_id?: string | null }) {
  const unpaid = e.payment_method === "payroll" && !e.safe_id && !e.wallet_id;
  if (unpaid && e.status === "approved" && Number(e.amount) === 0) return { label: "معتمد", tone: "success" as const };
  if (unpaid && e.status === "approved") return { label: "معتمد، لسه ما اتصرفش", tone: "warning" as const };
  if (unpaid && e.status === "cancelled") return { label: "ملغى", tone: "muted" as const };
  return EXPENSE_STATUS[e.status] ?? { label: e.status, tone: "muted" as const };
}

export const INTERVAL_LABEL: Record<RecurringInterval, string> = { weekly: "أسبوعياً", monthly: "شهرياً", yearly: "سنوياً" };

export interface ExpenseActions {
  /** "full": every field (a draft); "notes": the notes and the recurrence only (decided). */
  edit: "full" | "notes";
  approve: boolean;
  reject: boolean;
  remove: boolean;
  cancel: boolean;
}

/** What can be done with an expense: only a draft is decided or edited in full; an approved one
 *  is cancelled (its money goes back), never deleted; payroll's is managed from the payroll screen. What a
 *  correction owes someone who left (`correction_id`) keeps its amount: only its notes change. */
export function expenseActions(e: { status: ExpenseStatus; payment_method?: string | null; correction_id?: string | null }): ExpenseActions {
  const draft = e.status === "draft";
  return {
    edit: draft && !e.correction_id ? "full" : "notes",
    approve: draft,
    reject: draft,
    remove: draft || e.status === "rejected",
    cancel: e.status === "approved" && e.payment_method !== "payroll",
  };
}

export interface ExpenseForm {
  description: string;
  amount: string;
  tax_amount: string;
  date: string;
  category_id: string;
  vendor_id: string;
  warehouse_id: string;
  payment_method: string;
  source: string;
  notes: string;
  is_recurring: boolean;
  recurring_interval: RecurringInterval;
  recurring_end_date: string;
}

/** The recurrence fields of a form as the API takes them: none when the expense doesn't recur. */
export function recurrenceBody(f: Pick<ExpenseForm, "is_recurring" | "recurring_interval" | "recurring_end_date">) {
  return f.is_recurring
    ? { is_recurring: true, recurring_interval: f.recurring_interval, recurring_end_date: f.recurring_end_date || null }
    : { is_recurring: false, recurring_interval: null, recurring_end_date: null };
}

/** Pages of a list of `total` rows, `size` a page (at least one). */
export function pageCount(total: number, size: number): number {
  return Math.max(1, Math.ceil((total || 0) / Math.max(1, size)));
}
