// Days whose records aren't in the books, because Accounting was off (docs: the module's README, "Missing days").
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { counted, type CountForms } from "@app/lib/countForm";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useAuth } from "@/stores/auth";

export interface MissingDay {
  day: string;
  records: Record<string, number>;
  /** A day of a closed month that must be reopened first: this one's own, or that of a record this day goes on from. */
  waits_for: string | null;
  said_by: string | null;
  said_at: string | null;
}
export interface MissingDays { days: MissingDay[]; entries_by_hand: number }
export interface AccountMove { code: string; name: string; name_en: string | null; debit: string; credit: string }
export interface DayTotals {
  day: string;
  problem: { kind: string | null; why: string; account: { name: string; name_en: string | null } | null } | null;
  accounts: AccountMove[];
  token: string | null;
}

addErpStrings({
  "أيام مش في الدفاتر": "Days missing from the books",
  "المحاسبة كانت مقفولة في الأيام دي. اللي حصل فيها متسجل عندك، ولما تسجّله في الدفاتر بينزل بتاريخ يومه.": "Accounting was off on these days. What happened is recorded, and posting it puts each thing in the books on its own day.",
  "فيه {days} مش في الدفاتر، لأن المحاسبة كانت مقفولة.": "{days} aren’t in the books, because Accounting was off.",
  "فيه {days} من {month} مش في الدفاتر، لأن المحاسبة كانت مقفولة.": "{days} of {month} aren’t in the books, because Accounting was off.",
  "شوفهم وسجّلهم": "See and post them", "شوف الأيام": "See the days",
  "فيه أيام مش في الدفاتر: {what}.": "Some days aren’t in the books: {what}.",
  "{days} مستنيين شهر مقفول يتفتح": "{days} waiting for a closed month to be reopened", "{days} سجّلتوهم بإيديكم": "{days} you entered yourselves",
  "اللي هينزل على كل حساب في {month}": "What each account will move by in {month}",
  "قارنه باللي عندك قبل ما تسجّل. لسه مفيش حاجة نزلت.": "Compare it with your own figures before posting. Nothing has gone in yet.",
  "من غير {days}: اللي واقف فيها مكتوب جنبها.": "Without {days}: what stops them is written beside each.",
  "الإجمالي": "Total", "الحساب": "Account", "مدين": "Debit", "دائن": "Credit", "اتسجل": "Posted",
  "الشهر المقفول بيفضل زي ما هو. لو عايز الأيام دي تدخل الدفاتر، افتحه الأول من": "A closed month stays as it is. To put these days in the books, reopen it first in",
  "في اليوم ده حاجة بتكمّل حركة من {day}، فبيدخل الدفاتر كله مع {month}.": "Something on this day goes on from a record of {day}, so the whole day goes in together with {month}.",
  "سجّلتوهم بإيديكم": "Entered by you", "{who} قال يوم {day} إنكم سجّلتوا الأيام دي بإيديكم، فمش هنسجّلها.": "On {day} {who} said you entered these days yourselves, so they won’t be posted.",
  "الأيام دي مش هتتسجل تاني": "These days won’t be posted again", "رجّعها للقايمة": "Put them back on the list",
  "{days}: {sales} و{others}": "{days}: {sales} and {others}", "{days}: {what}": "{days}: {what}",
  "سجّلناهم بإيدينا": "We entered them ourselves", "سجّلهم في الدفاتر": "Post them in the books",
  "بنسجّل… {n} من {of}": "Posting… {n} of {of}", "تقدر تسيب الصفحة، واللي فاضل هتلاقيه هنا.": "You can leave this page. What’s left will still be here.", "وقّف": "Stop",
  "{days} دخلوا الدفاتر": "{days} are now in the books", "شوف القيود": "See the entries", "جرّب تاني": "Try again", "{done} اتسجلوا، ولسه {left}": "{done} posted, {left} left",
  "افتح دليل الحسابات": "Open the chart of accounts", "اليوم ده مش هيتسجل: حساب «{name}» موقوف. شغّله، وارجع هنا سجّل اليوم.": "This day can’t be posted: the account “{name}” is stopped. Turn it on, then come back here to post the day.",
  "اليوم ده ماتسجلش: {why}": "This day wasn’t posted: {why}",
  "اللي متسجل في {day} اتغيّر بعد ما الأرقام اتعرضت، فماسجّلناهوش. راجع الأرقام الجديدة وسجّل تاني.": "What is recorded on {day} changed after the figures were shown, so it wasn’t posted. Check the new figures and post again.",
  "سجّلتوا الأيام دي في الدفاتر بإيديكم؟": "Did you enter these days in the books yourselves?",
  "مش هنسجّلها، وهتلاقيها هنا لو حبيت ترجّعها للقايمة. اللي هيتسجل على الأيام دي بعد كده هيظهر لوحده.": "We won’t post them, and they stay here if you want them back on the list. Anything recorded on these days later will show up by itself.",
  "أيوه، سجّلناهم": "Yes, we did", "لسه": "Not yet",
  "{entries} بعد ما المحاسبة وقفت. لو فيه حاجة منهم عن الأيام دي، اعكسه قبل ما تسجّلها عشان ماتتحسبش مرتين.": "{entries} since Accounting was turned off. If any of it covers these days, reverse it first, or they will be counted twice.",
  "شوف القيود اليدوية": "See the entries written by hand", "كل الأيام في الدفاتر": "Every day is in the books", "مفيش حاجة ناقصة من الدفاتر.": "Nothing is missing from the books.",
  "اشتغلت «المحاسبة»": "Accounting is on", "بعدين": "Later", "شوف الأيام وسجّلها": "See the days and post them",
  "فيه {days} بين {from} و{to} مش في الدفاتر، لأن المحاسبة كانت مقفولة. اللي حصل فيهم متسجل عندك.": "{days} between {from} and {to} aren’t in the books, because Accounting was off. What happened on them is recorded.",
  "فيه {days} ({from}) مش في الدفاتر، لأن المحاسبة كانت مقفولة. اللي حصل فيه متسجل عندك.": "{days} ({from}) isn’t in the books, because Accounting was off. What happened on it is recorded.",
  "اللي هيحصل وهي مقفولة مش هينزل في الدفاتر. لما تشغّلها تاني هنعرض عليك تسجّله بتاريخه.": "What happens while it’s off won’t go into the books. When you turn it on again, you can post it on its own dates.",
  "مش قادرين نحسب {month}": "{month} couldn’t be worked out",
});

type Name = { ar: CountForms; en: [string, string] };
const NAMES: Record<string, Name> = {
  day: { ar: ["يوم واحد", "يومين", "{n} أيام", "{n} يوم"], en: ["day", "days"] },
  other: { ar: ["حركة تانية", "حركتين تانيين", "{n} حركات تانية", "{n} حركة تانية"], en: ["other record", "other records"] },
  record: { ar: ["حركة واحدة", "حركتين", "{n} حركات", "{n} حركة"], en: ["record", "records"] },
  by_hand: { ar: ["فيه قيد يدوي اتكتب", "فيه قيدين يدويين اتكتبوا", "فيه {n} قيود يدوية اتكتبت", "فيه {n} قيد يدوي اتكتب"], en: ["journal entry was written by hand", "journal entries were written by hand"] },
  sale: { ar: ["فاتورة بيع", "فاتورتين بيع", "{n} فواتير بيع", "{n} فاتورة بيع"], en: ["sale", "sales"] },
  sale_undone: { ar: ["إلغاء فاتورة", "إلغاء فاتورتين", "إلغاء {n} فواتير", "إلغاء {n} فاتورة"], en: ["sale cancelled", "sales cancelled"] },
  sale_return: { ar: ["مرتجع", "مرتجعين", "{n} مرتجعات", "{n} مرتجع"], en: ["return", "returns"] },
  expense: { ar: ["مصروف", "مصروفين", "{n} مصروفات", "{n} مصروف"], en: ["expense", "expenses"] },
  expense_undone: { ar: ["إلغاء مصروف", "إلغاء مصروفين", "إلغاء {n} مصروفات", "إلغاء {n} مصروف"], en: ["expense cancelled", "expenses cancelled"] },
  purchase: { ar: ["استلام مشتريات", "استلامين مشتريات", "{n} استلامات مشتريات", "{n} استلام مشتريات"], en: ["purchase received", "purchases received"] },
  purchase_return: { ar: ["مرتجع مشتريات", "مرتجعين مشتريات", "{n} مرتجعات مشتريات", "{n} مرتجع مشتريات"], en: ["return to a supplier", "returns to suppliers"] },
  customers: { ar: ["حركة عميل", "حركتين عملاء", "{n} حركات عملاء", "{n} حركة عملاء"], en: ["customer payment or change", "customer payments and changes"] },
  suppliers: { ar: ["حركة مورد", "حركتين موردين", "{n} حركات موردين", "{n} حركة موردين"], en: ["supplier payment or change", "supplier payments and changes"] },
  money: { ar: ["حركة درج أو خزنة", "حركتين أدراج وخزن", "{n} حركات أدراج وخزن", "{n} حركة أدراج وخزن"], en: ["drawer or safe movement", "drawer and safe movements"] },
  shift: { ar: ["فرق درج", "فرقين أدراج", "{n} فروق أدراج", "{n} فرق أدراج"], en: ["drawer difference", "drawer differences"] },
  stock: { ar: ["تسوية مخزون", "تسويتين مخزون", "{n} تسويات مخزون", "{n} تسوية مخزون"], en: ["stock adjustment", "stock adjustments"] },
  cost: { ar: ["تغيير تكلفة", "تغييرين تكلفة", "{n} تغييرات تكلفة", "{n} تغيير تكلفة"], en: ["cost change", "cost changes"] },
  staff: { ar: ["حركة مرتبات", "حركتين مرتبات", "{n} حركات مرتبات", "{n} حركة مرتبات"], en: ["salary or advance", "salaries and advances"] },
  clinic_payment: { ar: ["دفعة عيادة", "دفعتين عيادة", "{n} دفعات عيادة", "{n} دفعة عيادة"], en: ["clinic payment", "clinic payments"] },
  imported: { ar: ["رصيد مستورد اتلغى", "رصيدين مستوردين اتلغوا", "{n} أرصدة مستوردة اتلغت", "{n} رصيد مستورد اتلغى"], en: ["imported balance undone", "imported balances undone"] },
};
// What the finder calls each record (accounting/services/gap.py), and the name it has here.
const CALLED: Record<string, string> = {
  customer_payment: "customers", customer_refund: "customers", customer_adjustment: "customers", customer_payment_undone: "customers",
  held: "customers", held_back: "customers", held_undone: "customers",
  supplier_payment: "suppliers", supplier_charge: "suppliers", supplier_owed: "suppliers", supplier_chosen: "suppliers",
  drawer: "money", drawer_undone: "money", revenue_delivery: "money", safe_deposit: "money", safe_withdrawal: "money", safe_move: "money", held_settled: "money",
  wallet_transfer: "money", wallet_reset: "money", shift_recount: "shift", sold_cost: "cost", cost_change: "cost", first_cost: "cost",
  payroll: "staff", payroll_paid: "staff", payroll_undone: "staff", hr_advance: "staff", hr_advance_undone: "staff",
  import_stock_undone: "imported", import_sold_cost_undone: "imported", import_customer_undone: "imported", import_supplier_undone: "imported",
};

export function useMissingWords() {
  const text = useErpText({ "مقفول": "Closed" });
  const many = (n: number, what: string) => {
    const name = NAMES[what] ?? NAMES.record;
    return text.en ? `${n} ${name.en[n === 1 ? 0 : 1]}` : counted(n, name.ar);
  };
  const days = (n: number) => many(n, "day");
  /** «14 فاتورة بيع، مصروف»: what a day holds, sales first. */
  const holds = (records: Record<string, number>) => {
    const sums = new Map<string, number>();
    for (const [kind, n] of Object.entries(records)) {
      const name = CALLED[kind] ?? (NAMES[kind] ? kind : "record");
      sums.set(name, (sums.get(name) ?? 0) + n);
    }
    const order = Object.keys(NAMES);
    return [...sums].sort((a, b) => order.indexOf(a[0]) - order.indexOf(b[0])).map(([name, n]) => many(n, name)).join(text.en ? ", " : "، ");
  };
  return { ...text, many, days, holds };
}

export const MISSING_DAYS = ["accounting", "missing-days"];

export function useMissingDays(onMount: true | "always" = true) {
  const can = useAuth((s) => s.can);
  return useQuery({ queryKey: MISSING_DAYS, queryFn: () => api.get<MissingDays>("/accounting/missing-days"), enabled: can("accounting:view"), staleTime: 60_000, refetchOnMount: onMount });
}

export const isOpen = (d: MissingDay) => !d.waits_for && !d.said_at;
export const monthOf = (d: MissingDay) => (d.waits_for ?? d.day).slice(0, 7);

/** The days in months, the oldest first. */
export function byMonth(days: MissingDay[]): [string, MissingDay[]][] {
  const out = new Map<string, MissingDay[]>();
  for (const d of days) out.set(monthOf(d), [...(out.get(monthOf(d)) ?? []), d]);
  return [...out].sort(([a], [b]) => a.localeCompare(b));
}

const recordsOf = (d: MissingDay) => Object.values(d.records).reduce((a, n) => a + n, 0);

/** As many days in a request as hold about 300 records: they are all worked out before it answers. */
export function inTurns(days: MissingDay[], records = 300): string[][] {
  const out: string[][] = [];
  let held = Infinity;
  for (const d of days) {
    if (held + recordsOf(d) > records || out[out.length - 1].length >= 31) { out.push([]); held = 0; }
    out[out.length - 1].push(d.day);
    held += recordsOf(d);
  }
  return out;
}

export async function fetchTotals(days: MissingDay[]): Promise<DayTotals[]> {
  const out: DayTotals[] = [];
  for (const some of inTurns(days)) out.push(...await api.get<DayTotals[]>(`/accounting/missing-days/totals?${some.map((d) => `day=${d}`).join("&")}`));
  return out;
}

export interface Moved { code: string; name: string; name_en: string | null; debit: number; credit: number }

/** What the days move each account by, together. In piastres while adding, so the two sides stay equal. */
export function addUp(totals: DayTotals[]): Moved[] {
  const out = new Map<string, Moved>();
  for (const a of totals.flatMap((t) => t.accounts)) {
    const key = `${a.code} ${a.name}`, was = out.get(key) ?? { code: a.code, name: a.name, name_en: a.name_en, debit: 0, credit: 0 };
    out.set(key, { ...was, debit: was.debit + Math.round(Number(a.debit) * 100), credit: was.credit + Math.round(Number(a.credit) * 100) });
  }
  return [...out.values()].map((m) => ({ ...m, debit: m.debit / 100, credit: m.credit / 100 })).sort((a, b) => a.code.localeCompare(b.code));
}
