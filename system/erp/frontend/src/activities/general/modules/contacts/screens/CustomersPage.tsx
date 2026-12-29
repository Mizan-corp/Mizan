import { useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronLeft,
  ChevronRight,
  FileText,
  HandCoins,
  Pencil,
  FileSpreadsheet,
  Plus,
  Power,
  Scale,
  ShieldAlert,
  Trash2,
  Undo2,
  Users,
  Wallet,
} from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { DropdownMenuGroup, DropdownMenuItem, DropdownMenuSeparator } from "@/components/kit/dropdown-menu";
import { ListFilters, ListRow, ListRows, ListSummary, ResponsiveList, RowAction, RowMenu } from "@/components/app/list";
import { Money, Num, PageHeader, SearchField, StatCard, StatusBadge, TablePagination, TableShell } from "@/components/app/shared";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { api } from "@/lib/api";
import { D, date, dateTime, money, moneyEGP, pound, readAmount, readSignedAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { useDebounced } from "@/lib/useDebounced";
import { useAuth } from "@/stores/auth";
import { Button, ConfirmDialog, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { sound } from "@/lib/sound";
import { RecordFormFields, cleanExtra, missingRequired, useRecordForm, type ExtraValues } from "@app/framework/forms";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { newClientId } from "@activities/general/modules/finance/api";
import { ExcelActions } from "@app/components/ExcelActions";
import { ImportDialog } from "@app/components/import/ImportDialog";
import { InactiveBalancesNotice } from "@app/components/InactiveBalancesNotice";
import { SampleTag } from "@app/components/SampleTag";
import { inCredit } from "@app/lib/customerBalance";
import { useErpText } from "@app/lib/erpStrings";
import "../contactsStrings";

interface Customer {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  name: string;
  phone: string | null;
  email?: string | null;
  tax_id?: string | null;
  address: string | null;
  balance: number | string;
  credit_limit: number | string | null;
  is_active: boolean;
  extra?: ExtraValues;
}

/** GET /customers/summary: the cards, over every customer of the filter. */
interface Summary {
  total: number;
  debtors: number;
  total_due: string;
  over_limit: number;
  /** Stopped customers whose account is still open; their balances are in total_due. */
  inactive_with_balance: number;
  inactive_balance: string;
}

/** One line of GET /customers/{id}/ledger, with the balance after it. */
interface LedgerLine {
  id: string;
  type: "invoice" | "return" | "payment" | "payment_reversal" | "opening" | "adjustment";
  ref: string;
  note: string | null;
  date: string;
  debit: number;
  credit: number;
  balance: number;
  /** Whether this user may reverse it; `in_drawer`: it went into a shift, so it is cancelled there. */
  can_reverse: boolean; in_drawer: boolean; method: string | null;
  /** On an invoice: what is still owed on it. */
  remaining: number | null;
  /** On a payment: what it settled, oldest first, and what is left of it as the customer's credit. */
  settled?: Settled[];
  left?: number;
}

/** What was settled: an invoice, or an amount put on the account by hand (then `invoice` is null). */
interface Settled { invoice: string | null; kind: "invoice" | "opening" | "adjustment"; amount: number }
interface OpenInvoice { id: string; invoice_number: string; created_at: string; total: number | string; due: number | string }

interface LedgerPage {
  items: LedgerLine[];
  total: number;
  page: number;
  pages: number;
}

const LEDGER_LABEL: Record<LedgerLine["type"], string> = {
  invoice: "فاتورة آجلة",
  return: "مرتجع",
  payment: "دفعة",
  payment_reversal: "عكس دفعة",
  opening: "رصيد قديم قبل ميزان",
  adjustment: "تسوية رصيد",
};

const SETTLED_SHOWN = 3;
/** «سدّدت INV-1 (100 ج.م)، INV-2 (50 ج.م) · يبقى رصيداً له 20 ج.م» */
function settledText({ t, tf, en }: ReturnType<typeof useErpText>, settled: Settled[], left: number): string {
  const shown = settled.slice(0, SETTLED_SHOWN)
    .map((x) => `${x.invoice ?? t(LEDGER_LABEL[x.kind === "opening" ? "opening" : "adjustment"])} (${moneyEGP(x.amount)})`);
  if (settled.length > SETTLED_SHOWN) shown.push(tf("وغيرها ({n})", { n: settled.length - SETTLED_SHOWN }));
  return [shown.length && tf("سدّدت {debts}", { debts: shown.join(en ? ", " : "، ") }),
          left > 0 && tf("يبقى رصيداً له {left}", { left: moneyEGP(left) })].filter(Boolean).join(" · ");
}
/** An invoice number stays on one line. */
const unbroken = (text: string) => text.split(/([A-Z]+-\d+)/).map((part, i) => (i % 2 ? <span key={i} className="whitespace-nowrap">{part}</span> : part));
/** A name of either language inside a sentence of the other. */
const isolated = (name: string | undefined) => (name ? `\u2068${name}\u2069` : "");
/** An amount as it is typed: the server sends it as a number or a string. */
const written = (v: number | string) => D(v).toFixed(2);

const LEDGER_PAGE = 50;
const emptyForm = { name: "", phone: "", email: "", tax_id: "", credit_limit: "", address: "" };

/** Where a customer's account stands, in one word; an account in credit is neither owing nor settled. */
function accountState(c: Customer): { word: string; tone: "destructive" | "due" | "info" | "success" } {
  const balance = D(c.balance || "0"), limit = D(c.credit_limit || "0");
  if (limit.gt(0) && balance.gt(limit)) return { word: "تجاوز السقف", tone: "destructive" };
  if (balance.gt(0)) return { word: "عليه مستحق", tone: "due" };
  if (balance.lt(0)) return { word: "ليه عندك", tone: "info" };
  return { word: "خالص", tone: "success" };
}

export default function CustomersPage() {
  const words = useErpText();
  const { t, tf, lang, locale } = words;
  const qc = useQueryClient();
  const { toast } = useToast();
  const can = useAuth((s) => s.can);
  const isManager = useAuth((s) => !!s.user?.is_manager);
  const manageMoney = can("finance") || isManager;   // write-offs, stopping and removing customers

  const [searchInput, setSearchInput] = useState("");
  const search = useDebounced(searchInput.trim());
  const [showInactive, setShowInactive] = useState(false);
  const [inactiveOwing, setInactiveOwing] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [formFor, setFormFor] = useState<"new" | Customer | null>(null);
  const [form, setForm] = useState(emptyForm);
  const [extra, setExtra] = useState<ExtraValues>({});
  const layout = useRecordForm("customer");
  const missing = missingRequired(layout.data, extra, locale);
  const [ledgerFor, setLedgerFor] = useState<Customer | null>(null);
  const [ledgerPage, setLedgerPage] = useState(1);
  const [payFor, setPayFor] = useState<Customer | null>(null);
  const [payAmount, setPayAmount] = useState("");
  const [paySource, setPaySource] = useState("");
  const [payInvoice, setPayInvoice] = useState("");  // empty: his oldest debts first
  const [payClientId, setPayClientId] = useState("");
  const [balanceFor, setBalanceFor] = useState<Customer | null>(null);
  const [newBalance, setNewBalance] = useState("");
  const [balanceNote, setBalanceNote] = useState("");
  const [removing, setRemoving] = useState<Customer | null>(null);
  const [reversing, setReversing] = useState<LedgerLine | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const [importing, setImporting] = useState(false);

  const include_inactive = showInactive ? "true" : undefined;
  const list = useQuery({
    queryKey: ["customers", search, showInactive, inactiveOwing, page, pageSize],
    queryFn: () => api.get<Customer[]>("/customers", {
      search: search || undefined, include_inactive, inactive_with_balance: inactiveOwing ? "true" : undefined,
      limit: pageSize, offset: (page - 1) * pageSize,
    }),
    placeholderData: keepPreviousData,
  });
  // The cards are about all the customers: a search changes the list, not them.
  const summary = useQuery({
    queryKey: ["customers", "summary", showInactive],
    queryFn: () => api.get<Summary>("/customers/summary", { include_inactive }),
    enabled: can("customers"),
  });
  const found = useQuery({
    queryKey: ["customers", "found", search, showInactive],
    queryFn: () => api.get<Summary>("/customers/summary", { search, include_inactive }),
    enabled: can("customers") && !!search,
    placeholderData: keepPreviousData,
  });
  const ledger = useQuery({
    queryKey: ["customer-ledger", ledgerFor?.id, ledgerPage],
    queryFn: () => api.get<LedgerPage>(`/customers/${ledgerFor!.id}/ledger`,
                                       { page: ledgerPage, page_size: LEDGER_PAGE, newest_first: "true" }),
    enabled: !!ledgerFor,
  });

  const refreshCustomers = () => {
    // His payments settle his invoices, so the sales screen changes with his account.
    for (const key of ["customers", "customer-open-invoices", "sales", "sales-summary", "sale"]) qc.invalidateQueries({ queryKey: [key] });
  };
  const openForm = (target: "new" | Customer) => {
    sound.click();
    setFormFor(target);
    if (target === "new") {
      setForm(emptyForm);
      setExtra({});
    } else {
      setForm({ name: target.name, phone: target.phone ?? "", email: target.email ?? "", tax_id: target.tax_id ?? "",
                credit_limit: target.credit_limit == null ? "" : String(target.credit_limit), address: target.address ?? "" });
      setExtra(target.extra ?? {});
    }
  };

  const save = useMutation({
    mutationFn: () => {
      const body: Record<string, unknown> = {
        name: form.name.trim(),
        phone: form.phone.trim() || null,
        email: form.email.trim() || null,
        tax_id: form.tax_id.trim() || null,
        credit_limit: readAmount(form.credit_limit, 2)?.toFixed(2) ?? null,
        address: form.address.trim() || null,
        extra: cleanExtra(extra),
      };
      // A new customer without a limit typed gets the workspace's default credit limit (contacts setting).
      if (formFor === "new" && !form.credit_limit.trim()) delete body.credit_limit;
      return formFor === "new" ? api.post("/customers", body) : api.put(`/customers/${(formFor as Customer).id}`, body);
    },
    onSuccess: () => {
      sound.success();
      toast("success", formFor === "new" ? t("أُضيف العميل") : t("حُفظت بيانات العميل"));
      setFormFor(null);
      refreshCustomers();
    },
    onError: () => sound.error(),
  });

  const openInvoices = useQuery({
    queryKey: ["customer-open-invoices", payFor?.id],
    queryFn: () => api.get<OpenInvoice[]>(`/customers/${payFor!.id}/open-invoices`),
    enabled: !!payFor,
  });
  const pay = useMutation({
    mutationFn: () =>
      api.post<{ settled: Settled[]; left: number }>(`/customers/${payFor!.id}/payments`, {
        amount: readAmount(payAmount, 2)!.toFixed(2), method: "cash", ...sourceFields(paySource), sale_id: payInvoice || null, client_id: payClientId,
      }),
    onSuccess: (paid) => {
      sound.success();
      setPayFor(null);
      qc.invalidateQueries({ queryKey: ["safes"] });
      qc.invalidateQueries({ queryKey: ["wallets"] });
      qc.invalidateQueries({ queryKey: ["customer-ledger"] });
      toast("success", tf("سُجّلت الدفعة. {settled}", { settled: settledText(words, paid.settled, paid.left).replaceAll("-", "-\u2060") }));
      refreshCustomers();
    },
    onError: () => sound.error(),
  });

  const setBalance = useMutation({
    mutationFn: () => api.put(`/customers/${balanceFor!.id}/balance`, { balance: readSignedAmount(newBalance, 2)!.toFixed(2), note: balanceNote || null }),
    onSuccess: () => {
      sound.success();
      toast("success", t("سُجّلت تسوية الرصيد"));
      setBalanceFor(null);
      qc.invalidateQueries({ queryKey: ["customer-ledger"] });
      refreshCustomers();
    },
    onError: () => sound.error(),
  });

  const setActive = useMutation({
    mutationFn: (c: Customer) => api.post(`/customers/${c.id}/${c.is_active ? "deactivate" : "activate"}`),
    onSuccess: (_d, c) => {
      sound.success();
      toast("success", c.is_active ? t("تم إيقاف العميل") : t("تمت إعادة تفعيل العميل"));
      refreshCustomers();
    },
    onError: (e) => {
      sound.error();
      toast("error", (e as Error).message);
    },
  });

  const remove = useMutation({
    mutationFn: (c: Customer) => api.del(`/customers/${c.id}`),
    onSuccess: () => {
      sound.success();
      toast("success", t("حُذف العميل"));
      setRemoving(null);
      refreshCustomers();
    },
    onError: (e) => {
      sound.error();
      setRemoving(null);
      toast("error", (e as Error).message);
    },
  });

  const reverse = useMutation({
    mutationFn: () => api.post(`/customers/payments/${reversing!.id}/reverse`, { reason: reverseReason.trim() }),
    onSuccess: () => {
      sound.success();
      toast("success", t("عُكست الدفعة وعاد المبلغ إلى رصيد العميل"));
      setReversing(null);
      qc.invalidateQueries({ queryKey: ["customer-ledger"] });
      qc.invalidateQueries({ queryKey: ["safes"] });
      qc.invalidateQueries({ queryKey: ["wallets"] });
      refreshCustomers();
    },
    onError: () => sound.error(),
  });

  const limitOk = !form.credit_limit.trim() || !!readAmount(form.credit_limit, 2);
  const balanceOk = !!readSignedAmount(newBalance, 2);
  // What the payment being typed will do, said before it is recorded.
  const amount = readAmount(payAmount, 2);
  const owed = D(payFor?.balance ?? 0);
  const chosen = openInvoices.data?.find((i) => i.id === payInvoice);
  const tooMuch = !!chosen && !!amount?.gt(D(chosen.due));
  const payEffect = chosen ? (tooMuch ? tf("المتبقي على هذه الفاتورة {due} فقط. لتحصيل أكثر اختر «الأقدم أولاً».", { due: moneyEGP(chosen.due) })
                                      : t("المبلغ كله لهذه الفاتورة."))
    : owed.lte(0) ? t("لا شيء عليه الآن. المبلغ كله يبقى رصيداً له يُخصم من شرائه الآجل القادم.")
    : amount?.gt(owed) ? tf("يزيد {extra} عن كل ما عليه، ويبقى رصيداً له يُخصم من شرائه الآجل القادم.", { extra: moneyEGP(amount.minus(owed)) })
    : openInvoices.data?.length === 0 ? t("لا فواتير مفتوحة عليه. المبلغ يسدّد المسجّل على حسابه.")
    : t("المبلغ يسدّد أقدم ما على العميل أولاً.");

  // One line of the statement, on a phone and on a computer. Invoices go by number, receipts by their
  // number on this account; an opening balance or adjustment reads by its label and note.
  const entryName = (l: LedgerLine) => (
    <>
      {t(LEDGER_LABEL[l.type] ?? l.type)}
      {l.type !== "opening" && l.type !== "adjustment" && <> <span className="num whitespace-nowrap text-muted-foreground">#{l.ref}</span></>}
    </>
  );
  const entryEffect = (l: LedgerLine) => (l.type === "payment" ? settledText(words, l.settled ?? [], l.left ?? 0)
    : l.type !== "invoice" || l.remaining === null ? ""
    : l.remaining > 0 ? tf("متبقي عليها {due}", { due: moneyEGP(l.remaining) }) : t("لم يبق عليها شيء"));
  const balanceAfter = (l: LedgerLine) => (l.balance < 0
    ? <span className="text-success-ink">{inCredit(l.balance, tf)}</span> : <Money value={l.balance} />);

  const customers = list.data ?? [];
  const s = summary.data;
  const matching = search ? found.data : s;
  // Without the counts (no permission for them), a full page means there may be another.
  const pages = matching
    ? Math.ceil((inactiveOwing ? matching.inactive_with_balance : matching.total) / pageSize)
    : page + (customers.length === pageSize ? 1 : 0);

  const openLedger = (c: Customer) => { sound.click(); setLedgerFor(c); setLedgerPage(1); };
  const openPay = (c: Customer) => {
    sound.click();
    setPayFor(c);
    setPayAmount(owes(c) ? written(c.balance) : "");
    setPaySource("");
    setPayInvoice("");
    setPayClientId(newClientId());
  };
  const owes = (c: Customer) => D(c.balance || "0").gt(0);
  const canPay = (c: Customer) => can("customers") && c.is_active;
  /** No minus for a customer in credit: the word beside it says whose the money is. */
  const balance = (c: Customer) => (
    <Money value={Math.abs(Number(c.balance || 0))} className={owes(c) ? "text-destructive-ink" : D(c.balance || "0").lt(0) ? "text-success-ink" : "text-muted-foreground"} />);
  const state = (c: Customer) => {
    const { word, tone } = accountState(c);
    return <StatusBadge status={word} label={t(word)} tone={tone} />;
  };
  const stopped = (c: Customer) => !c.is_active && <StatusBadge status="موقوف" label={t("موقوف")} tone="secondary" />;
  /** `opened`: beside the title of an opened customer, where an advance payment has no button of its
   *  own. What it opens takes the statement's place. */
  const rowMenu = (c: Customer, opened = false) => (can("customers") || manageMoney) && (
    <RowMenu label={tf("إجراءات {name}", { name: c.name })}>
      {can("customers") && (
        <DropdownMenuGroup>
          {opened && canPay(c) && !owes(c) && <DropdownMenuItem onClick={() => { setLedgerFor(null); openPay(c); }}><HandCoins /> {t("دفعة مقدمة")}</DropdownMenuItem>}
          <DropdownMenuItem onClick={() => { setLedgerFor(null); openForm(c); }}><Pencil /> {t("تعديل")}</DropdownMenuItem>
        </DropdownMenuGroup>
      )}
      {manageMoney && (
        <>
          <DropdownMenuSeparator />
          <DropdownMenuGroup>
            <DropdownMenuItem onClick={() => { setLedgerFor(null); setBalanceFor(c); setNewBalance(written(c.balance)); setBalanceNote(""); }}><Scale /> {t("تسوية الرصيد")}</DropdownMenuItem>
            <DropdownMenuItem disabled={setActive.isPending} onClick={() => { setLedgerFor(null); setActive.mutate(c); }}><Power /> {t(c.is_active ? "إيقاف" : "تفعيل")}</DropdownMenuItem>
            <DropdownMenuItem variant="destructive" onClick={() => { setLedgerFor(null); setRemoving(c); }}><Trash2 /> {t("حذف")}</DropdownMenuItem>
          </DropdownMenuGroup>
        </>
      )}
    </RowMenu>
  );

  const reversible = !!ledger.data?.items.some((l) => l.can_reverse);
  const reverseButton = (l: LedgerLine) => (
    <Button variant="ghost" size="sm" className="h-7 gap-1 text-[11px] text-destructive-ink max-md:h-11 max-md:text-xs"
            onClick={() => { setReversing(l); setReverseReason(""); reverse.reset(); }}>
      <Undo2 className="size-3.5" /> {t("عكس")}
    </Button>
  );

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("العملاء")}
        actions={can("customers") && (
          <>
            <ExcelActions list="customers" params={{ search, include_inactive: String(showInactive), inactive_with_balance: String(inactiveOwing) }}
                          onImport={() => setImporting(true)} />
            <Button onClick={() => openForm("new")} className="font-semibold">
              <Plus className="size-4" />
              {t("عميل جديد")}
            </Button>
          </>
        )}
      />
      <ImportDialog open={importing} onClose={() => setImporting(false)} path="/customers/import" entity="customers"
                    noun={["العملاء", "Customers"]} onImported={refreshCustomers} />

      <ListSummary figures={[{ label: t("إجمالي المديونيات"), value: s ? <Money value={Number(s.total_due)} /> : "—" }]}
                   notes={s && [
                     <><Num value={s.debtors} /> {t("عليهم فلوس من")} <Num value={s.total + (showInactive ? 0 : s.inactive_with_balance)} /> {t("عميل")}</>,
                     s.over_limit > 0 && <><Num value={s.over_limit} /> {t("فوق الحد المسموح")}</>,
                   ]} />
      <div className="hidden gap-4 md:grid md:grid-cols-2 lg:grid-cols-4">
        <StatCard label={t("إجمالي المديونيات")} hint={t("مستحقات آجلة لدى العملاء")} icon={Wallet}
                  value={s ? <Money value={Number(s.total_due)} className={D(s.total_due).gt(0) ? "text-destructive-ink" : ""} /> : "—"} />
        <StatCard label={t("العملاء المدينون")} hint={t("عليهم أرصدة قائمة للدفع")} icon={HandCoins}
                  value={s ? <>
                    <Num value={s.debtors} />{" "}
                    <span className="text-xs font-normal text-muted-foreground">{t("من أصل")} <Num value={s.total + (showInactive ? 0 : s.inactive_with_balance)} /></span>
                  </> : "—"} />
        <StatCard label={t("تجاوز الحد الائتماني")} hint={t("تخطوا سقف الائتمان المسموح")} icon={ShieldAlert}
                  tone={s?.over_limit ? "warning" : "default"} value={s ? <Num value={s.over_limit} /> : "—"} />
        <StatCard label={t("العملاء المسجلون")} hint={t(showInactive ? "مع الموقوفين" : "النشطون فقط")} icon={Users}
                  value={s ? <Num value={s.total} /> : "—"} />
      </div>

      <ListFilters active={showInactive ? 1 : 0}
                   search={<SearchField value={searchInput} onChange={(v) => { setSearchInput(v.slice(0, 128)); setPage(1); }}
                                        placeholder={t("اسم العميل أو رقم الهاتف")} />}>
        <label className="col-span-2 flex items-center gap-2 text-sm text-muted-foreground max-md:min-h-11 md:h-9">
          <input type="checkbox" className="size-4 max-md:size-5" checked={showInactive} onChange={(e) => { setShowInactive(e.target.checked); setPage(1); }} />
          {t("إظهار العملاء الموقوفين")}
        </label>
      </ListFilters>
      {s && (
        <InactiveBalancesNotice count={s.inactive_with_balance} total={s.inactive_balance} noun="عميل" showing={inactiveOwing}
                                onShow={() => { setInactiveOwing(true); setPage(1); }} onClear={() => { setInactiveOwing(false); setPage(1); }} />
      )}

      {list.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
          {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
        </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : customers.length === 0 ? (
        search || inactiveOwing ? <Empty text={t("لا يوجد عملاء مطابقون")} hint={t("جرّب البحث بكلمة أخرى")} /> : (
          <Empty text={t("لسه مفيش عملاء")} hint={t("ضيف أول عميل، أو هات عملاءك كلهم من ملف Excel.")}
            action={can("customers") && (
              <div className="flex flex-wrap justify-center gap-2">
                <Button onClick={() => openForm("new")}><Plus className="size-4" /> {t("ضيف أول عميل")}</Button>
                <Button variant="outline" onClick={() => setImporting(true)}><FileSpreadsheet className="size-4" /> {t("استيراد من Excel")}</Button>
              </div>
            )} />
        )
      ) : (
        <ResponsiveList tableFrom={900} table={
          <TableShell>
            <Table>
              <TableHeader>
                <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                  <TableHead className="p-3 text-start"><span className="block min-w-36">{t("العميل")}</span></TableHead>
                  <TableHead className="p-3 text-start">{t("الهاتف")}</TableHead>
                  <TableHead className="p-3 text-start">{t("الرصيد القائم")}</TableHead>
                  <TableHead className="p-3 text-start">{t("الحد الائتماني")}</TableHead>
                  <TableHead className="p-3 text-center">{t("حالة الائتمان")}</TableHead>
                  <TableHead className="p-3 text-end">{t("الإجراءات")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {customers.map((c) => (
                  <TableRow key={c.id} className="border-b border-border/40 text-xs transition-colors hover:bg-muted/30 last:border-0">
                    <TableCell className="w-full max-w-0 p-3 font-semibold text-foreground">
                      <span className="flex items-center gap-2"><bdi lang={lang(c.name)} title={c.name} className="min-w-0 truncate">{c.name}</bdi><SampleTag show={c.is_demo} />{stopped(c)}</span>
                    </TableCell>
                    <TableCell className="p-3 text-muted-foreground"><Num value={c.phone ?? "—"} /></TableCell>
                    <TableCell className="p-3 font-bold">{balance(c)}</TableCell>
                    <TableCell className="p-3 text-muted-foreground">{c.credit_limit ? <Money value={Number(c.credit_limit)} /> : t("غير محدد")}</TableCell>
                    <TableCell className="p-3 text-center">{state(c)}</TableCell>
                    <TableCell className="p-3 text-end">
                      <div className="flex items-center justify-end gap-1">
                        <Button variant="ghost" className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground" onClick={() => openLedger(c)}>
                          <FileText className="size-3.5" /> {t("كشف حساب")}
                        </Button>
                        {canPay(c) && (
                          <Button size="sm" variant={owes(c) ? "default" : "outline"} className="h-8 gap-1.5 px-2.5 text-xs font-semibold" onClick={() => openPay(c)}>
                            <HandCoins className="size-3.5" /> {t(owes(c) ? "تحصيل دفعة" : "دفعة مقدمة")}
                          </Button>
                        )}
                        {rowMenu(c)}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableShell>
        }>
          <ListRows label={t("العملاء")}>
            {customers.map((c) => {
              const { word, tone } = accountState(c);
              const settled = tone === "success";
              return (
                <ListRow key={c.id} title={<span lang={lang(c.name)}>{c.name}</span>} openLabel={`${c.name} · ${t("كشف حساب")}`} onOpen={() => openLedger(c)}
                         amount={settled ? <span className="text-[13px] font-normal text-muted-foreground">{t(word)}</span> : balance(c)}
                         details={[c.is_demo && <SampleTag show />, c.phone && <Num value={c.phone} />, !c.is_active && t("موقوف"), tone === "destructive" && <span className="text-destructive-ink">{t(word)}</span>]}
                         aside={owes(c) && canPay(c) ? (
                           <RowAction aria-label={tf("تحصيل دفعة من {name}", { name: c.name })} onClick={() => openPay(c)}>{t("تحصيل")}</RowAction>
                         ) : tone === "info" && t(word)} />
              );
            })}
          </ListRows>
        </ResponsiveList>
      )}

      {!list.isLoading && !list.isError && customers.length > 0 && (
        <TablePagination page={page} pages={pages} onPage={setPage} pageSize={pageSize} onPageSize={(n) => { setPageSize(n); setPage(1); }} />
      )}

      {/* Create / edit */}
      <Modal open={!!formFor} onClose={() => setFormFor(null)} title={formFor === "new" ? t("إضافة عميل جديد") : t("تعديل بيانات العميل")}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!save.isPending && form.name.trim() && !missing.length && limitOk) save.mutate();
          }}
          className="flex flex-col gap-4"
        >
          <RecordFormFields
            record="customer"
            required={["name"]}
            wide={["address"]}
            extra={extra}
            onExtra={setExtra}
            builtin={{
              name: (
                <Input id="f-customer-name" autoFocus maxLength={128} value={form.name}
                       onChange={(e) => setForm({ ...form, name: e.target.value })}
                       placeholder={t("مثال: شركة النصر للمقاولات أو الأستاذ محمد علي")} required />
              ),
              phone: (
                <Input id="f-customer-phone" className="num text-xs" dir="ltr" maxLength={32} placeholder="01012345678" value={form.phone}
                       onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              ),
              credit_limit: (
                <AmountInput id="f-customer-credit_limit" className="text-xs" placeholder={formFor === "new" ? t("فارغ: الحد الافتراضي للمنشأة") : t("فارغ: بلا حد")}
                             value={form.credit_limit} onChange={(credit_limit) => setForm({ ...form, credit_limit })} />
              ),
              email: (
                <Input id="f-customer-email" type="email" className="text-xs" dir="ltr" maxLength={254} placeholder="name@example.com" value={form.email}
                       onChange={(e) => setForm({ ...form, email: e.target.value })} />
              ),
              tax_id: (
                <Input id="f-customer-tax_id" className="num text-xs" dir="ltr" maxLength={64} value={form.tax_id}
                       onChange={(e) => setForm({ ...form, tax_id: e.target.value })} />
              ),
              address: <Input id="f-customer-address" maxLength={500} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />,
            }}
          />
          {missing.length > 0 && <p className="text-xs text-muted-foreground">{tf("حقول مطلوبة: {fields}", { fields: missing.join(t("، ")) })}</p>}
          {formFor === "new" && manageMoney && (
            <p className="text-[11px] text-muted-foreground">{t("لو عليه رصيد قديم قبل ميزان، يُسجَّل بعد الحفظ من زر «تسوية الرصيد».")}</p>
          )}
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
          <StillNeeded items={[!form.name.trim() && "الاسم", !limitOk && "الحد الائتماني"]} />
          <Button type="submit" className="w-full h-10 font-bold" disabled={save.isPending || !form.name.trim() || missing.length > 0 || !limitOk}>
            {save.isPending ? <Spinner /> : t("حفظ")}
          </Button>
        </form>
      </Modal>

      {/* Opening balance or correction */}
      <Modal open={!!balanceFor} onClose={() => setBalanceFor(null)} title={tf("تسوية رصيد — {name}", { name: balanceFor?.name ?? "" })}>
        <form className="flex flex-col gap-4"
              onSubmit={(e) => { e.preventDefault(); if (!setBalance.isPending && balanceOk) setBalance.mutate(); }}>
          <p className="text-xs text-muted-foreground leading-relaxed">
            {t("أدخل الرصيد الصحيح للعميل. يُسجَّل الفرق تسويةً (أو «رصيد قديم قبل ميزان» لعميل بلا حركات) ويظهر في كشف الحساب، ولا يُستبدل الرصيد دون أثر. تخفيض الرصيد إعدام لدين.")}
          </p>
          <div className="rounded-xl border border-border/80 bg-muted/30 p-3 text-xs">
            {t("الرصيد الحالي:")} <strong><Money value={Number(balanceFor?.balance ?? 0)} /></strong>
          </div>
          <div>
            <label htmlFor="new-balance" className="mb-1.5 block text-xs font-semibold">{t("الرصيد الصحيح (ج.م) *")}</label>
            <AmountInput id="new-balance" className="text-lg font-bold" minus value={newBalance} onChange={setNewBalance} />
          </div>
          <div>
            <label htmlFor="balance-note" className="mb-1.5 block text-xs font-semibold">{t("السبب")}</label>
            <Input id="balance-note" maxLength={500} value={balanceNote} onChange={(e) => setBalanceNote(e.target.value)} />
          </div>
          {setBalance.isError && <ErrorBox message={(setBalance.error as Error).message} />}
          <StillNeeded items={[!balanceOk && "الرصيد الصحيح"]} />
          <Button type="submit" className="w-full h-10 font-bold" disabled={setBalance.isPending || !balanceOk}>
            {setBalance.isPending ? <Spinner /> : t("تسجيل التسوية")}
          </Button>
        </form>
      </Modal>

      {/* Collect a payment */}
      <Modal open={!!payFor} onClose={() => setPayFor(null)} title={tf("تحصيل دفعة — {name}", { name: isolated(payFor?.name) })}>
        <form onSubmit={(e) => { e.preventDefault(); if (!pay.isPending && amount?.gt(0) && !tooMuch) pay.mutate(); }} className="flex flex-col gap-4">
          <div className="rounded-xl border border-border/80 bg-muted/30 p-3 text-xs">
            {owed.lt(0) ? <strong className="text-sm font-bold text-success-ink">{inCredit(owed, tf)}</strong> : <>
              <span className="text-muted-foreground">{t("الرصيد المستحق القائم:")} </span>
              <strong className={`text-sm font-bold ${owed.gt(0) ? "text-destructive-ink" : "text-foreground"}`}><Money value={owed.toNumber()} /></strong>
            </>}
          </div>
          <div>
            <label htmlFor="pay-amount" className="mb-1.5 block text-xs font-semibold text-foreground">{tf("المبلغ المحصّل ({egp}) *", { egp: pound() })}</label>
            <AmountInput id="pay-amount" autoFocus className="text-lg font-bold max-md:h-11" positive placeholder="0.00" value={payAmount}
                   onChange={setPayAmount} aria-describedby="pay-effect" aria-invalid={tooMuch || undefined} required />
          </div>
          <div>
            {openInvoices.data?.length !== 0 && (
              <>
                <label htmlFor="pay-invoice" className="mb-1.5 block text-xs font-semibold text-foreground">{t("تسدّد")}</label>
                <Select id="pay-invoice" value={payInvoice} disabled={!openInvoices.data} className="text-ellipsis"
                        onChange={(e) => {
                          const invoice = openInvoices.data?.find((i) => i.id === e.target.value);
                          setPayInvoice(e.target.value);
                          setPayAmount(invoice ? written(invoice.due) : owed.gt(0) ? written(owed.toString()) : "");
                        }}>
                  <option value="">{t("الأقدم أولاً")}</option>
                  {openInvoices.data?.map((i) => (
                    <option key={i.id} value={i.id}>
                      {tf("{invoice} · متبقي {due} · {date}", { invoice: i.invoice_number, date: date(i.created_at), due: money(i.due) })}
                    </option>
                  ))}
                </Select>
              </>
            )}
            <p id="pay-effect" aria-live="polite" className={`mt-1 text-[11px] ${tooMuch ? "font-medium text-destructive-ink" : amount?.gt(owed) && !chosen ? "font-medium text-foreground" : "text-muted-foreground"}`}>
              {payEffect}
            </p>
            {openInvoices.isError && <div className="mt-3"><ErrorBox message={(openInvoices.error as Error).message} onRetry={() => openInvoices.refetch()} /></div>}
          </div>
          <div>
            <label htmlFor="pay-source" className="mb-1.5 block text-xs font-semibold text-foreground">{t("استُلم المبلغ في")}</label>
            <PaySourceSelect id="pay-source" value={paySource} onChange={setPaySource} emptyLabel={t("درج ورديتي المفتوحة (نقدي)")} />
            <p className="mt-1 text-[11px] text-muted-foreground">{t("بدون وردية مفتوحة اختر الخزنة أو الحساب البنكي أو المحفظة التي استلمت المبلغ.")}</p>
          </div>
          {pay.isError && <ErrorBox message={(pay.error as Error).message} />}
          <StillNeeded items={[!amount?.gt(0) && "المبلغ المحصّل"]} />
          <Button type="submit" className="w-full h-11 font-bold" disabled={pay.isPending || !amount?.gt(0) || tooMuch}>
            {pay.isPending ? <Spinner /> : t("تأكيد تسجيل الدفعة")}
          </Button>
        </form>
      </Modal>

      {/* Statement */}
      <Modal open={!!ledgerFor} onClose={() => setLedgerFor(null)} title={tf("كشف حساب العميل — {name}", { name: isolated(ledgerFor?.name) })} wide>
        {ledgerFor && (
          <div className="mb-4 flex items-center justify-between gap-3 md:hidden">
            <span className="text-lg font-semibold">{balance(ledgerFor)}</span>
            <span className="flex items-center gap-1">
              {owes(ledgerFor) && canPay(ledgerFor) && (
                <Button className="h-11" onClick={() => { setLedgerFor(null); openPay(ledgerFor); }}><HandCoins className="size-4" /> {t("تحصيل دفعة")}</Button>
              )}
              {rowMenu(ledgerFor, true)}
            </span>
          </div>
        )}
        {ledger.isLoading ? (
          <div className="grid place-items-center p-8"><Spinner /></div>
        ) : ledger.isError ? (
          <ErrorBox message={(ledger.error as Error).message} onRetry={() => ledger.refetch()} />
        ) : !ledger.data?.items.length ? (
          <Empty text={t("لا توجد حركات مسجلة")} hint={t("لم تتم حركات بيع آجل أو دفعات لهذا العميل بعد")} />
        ) : (
          <div className="flex flex-col gap-3">
            <ResponsiveList table={
              <TableShell>
                <Table>
                  <TableHeader>
                    <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                      <TableHead className="p-3 text-start">{t("التاريخ والوقت")}</TableHead>
                      <TableHead className="w-full p-3 text-start">{t("العملية")}</TableHead>
                      <TableHead className="p-3 text-start">{t("مدين (+)")}</TableHead>
                      <TableHead className="p-3 text-start">{t("دائن (−)")}</TableHead>
                      <TableHead className="p-3 text-start">{t("الرصيد بعدها")}</TableHead>
                      {reversible && <TableHead className="p-3" />}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {ledger.data.items.map((l) => (
                      <TableRow key={l.id} className="border-b border-border/40 text-xs hover:bg-muted/30 last:border-0">
                        <TableCell className="p-3 text-muted-foreground"><Num value={dateTime(l.date)} /></TableCell>
                        <TableCell className="p-3 font-medium whitespace-normal text-foreground">
                          {entryName(l)}
                          {l.note ? <span className="text-muted-foreground"> — {l.note}</span> : null}
                          {entryEffect(l) && <span className="mt-0.5 block text-[11px] font-normal text-muted-foreground">{unbroken(entryEffect(l))}</span>}
                        </TableCell>
                        <TableCell className="p-3 font-bold text-destructive-ink">{l.debit ? <Money value={l.debit} currency={false} /> : "—"}</TableCell>
                        <TableCell className="p-3 font-bold text-success-ink">{l.credit ? <Money value={l.credit} currency={false} /> : "—"}</TableCell>
                        <TableCell className="p-3 font-bold">{balanceAfter(l)}</TableCell>
                        {reversible && <TableCell className="p-3 text-end">{l.can_reverse && reverseButton(l)}</TableCell>}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </TableShell>
            }>
              <ListRows label={t("كشف حساب")}>
                {ledger.data.items.map((l) => (
                  // Not a ListRow: that keeps its details on one line, and what a payment settled may need two.
                  <li key={l.id} className="flex flex-col gap-1 border-b border-border/50 px-4 py-4 text-[15px] leading-6 last:border-0">
                    <div className="flex items-baseline gap-4">
                      <span className="min-w-0 flex-1 font-medium text-foreground">{entryName(l)}</span>
                      <span className="shrink-0 font-semibold">
                        {l.credit ? <span className="text-success-ink">− <Money value={l.credit} /></span> : <>+ <Money value={l.debit} /></>}
                      </span>
                    </div>
                    {l.note && <p className="text-[13px] text-muted-foreground">{l.note}</p>}
                    {entryEffect(l) && <p className="text-[13px] text-muted-foreground">{unbroken(entryEffect(l))}</p>}
                    <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-[13px] text-muted-foreground">
                      <Num value={dateTime(l.date)} />
                      <span>{t("الرصيد بعدها")} <span className="font-semibold">{balanceAfter(l)}</span></span>
                    </div>
                    {l.can_reverse && (
                      <div className="text-[13px]">
                        <RowAction onClick={() => { setReversing(l); setReverseReason(""); reverse.reset(); }}>{t("عكس")}</RowAction>
                      </div>
                    )}
                  </li>
                ))}
              </ListRows>
            </ResponsiveList>
            {ledger.data.pages > 1 && (
              <div className="flex items-center justify-center gap-3 text-xs">
                <Button variant="outline" size="sm" disabled={ledgerPage <= 1} onClick={() => setLedgerPage(ledgerPage - 1)} aria-label={t("الأحدث")}>
                  <ChevronRight className="size-4 ltr:rotate-180" />
                </Button>
                <span className="num text-muted-foreground">
                  {tf("صفحة {page} من {pages} ({n} حركة)", { page: ledgerPage, pages: ledger.data.pages, n: ledger.data.total })}
                </span>
                <Button variant="outline" size="sm" disabled={ledgerPage >= ledger.data.pages} onClick={() => setLedgerPage(ledgerPage + 1)} aria-label={t("الأقدم")}>
                  <ChevronLeft className="size-4 ltr:rotate-180" />
                </Button>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Reverse a receipt */}
      <Modal open={!!reversing} onClose={() => setReversing(null)} title={words.en ? "Reverse a payment" : "عكس دفعة"}>
        <form className="flex flex-col gap-4"
              onSubmit={(e) => { e.preventDefault(); if (!reverse.isPending && reverseReason.trim().length >= 3) reverse.mutate(); }}>
          {reverse.isError ? <ErrorBox message={(reverse.error as Error).message} /> : (
            <>
              <p className="text-xs text-muted-foreground leading-relaxed">
                {tf(reversing?.in_drawer && reversing.method !== "wallet"
                  ? "يخرج مبلغ {amount} من درج الوردية المفتوحة، ويعود مستحقاً على العميل. تبقى الدفعة وعكسها في الكشف."
                  : "يخرج مبلغ {amount} من الخزنة أو المحفظة التي استلمته، ويعود مستحقاً على العميل، ويُعكس قيده. تبقى الدفعة وعكسها في الكشف.",
                    { amount: moneyEGP(reversing?.credit ?? 0) })}
              </p>
              <div>
                <label htmlFor="reverse-reason" className="mb-1.5 block text-xs font-semibold">{t("السبب *")}</label>
                <Input id="reverse-reason" autoFocus maxLength={500} value={reverseReason} onChange={(e) => setReverseReason(e.target.value)} />
              </div>
            </>
          )}
          <div className="flex gap-2.5">
            {!reverse.isError && (
              <Button type="submit" variant="danger" className="h-10 flex-1 font-bold" disabled={reverse.isPending || reverseReason.trim().length < 3}>
                {reverse.isPending ? <Spinner /> : t("تأكيد العكس")}
              </Button>
            )}
            <Button key={reverse.isError ? "refused" : "asked"} type="button" autoFocus={reverse.isError} variant={reverse.isError ? "outline" : "ghost"}
                    className="h-10 flex-1 font-medium" onClick={() => setReversing(null)}>{t("رجوع")}</Button>
          </div>
        </form>
      </Modal>

      <ConfirmDialog
        open={!!removing}
        onClose={() => setRemoving(null)}
        onConfirm={() => removing && remove.mutate(removing)}
        title={tf("حذف {name}", { name: removing?.name ?? "" })}
        message={t("يُحذف العميل فقط إذا لم تكن له أي حركة. العميل الذي له حركات يُوقف بدلاً من حذفه.")}
        confirmLabel={t("حذف")}
      />
    </div>
  );
}
