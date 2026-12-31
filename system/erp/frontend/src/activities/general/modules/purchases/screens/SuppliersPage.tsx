import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  FileText,
  FileSpreadsheet,
  HandCoins,
  Pencil,
  Plus,
  Power,
} from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { DropdownMenuGroup, DropdownMenuItem, DropdownMenuSeparator } from "@/components/kit/dropdown-menu";
import { ListFilters, ListRow, ListRows, ListSummary, ResponsiveList, RowAction, RowMenu } from "@/components/app/list";
import { Money, Num, PageHeader, SearchField, StatusBadge } from "@/components/app/shared";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { api } from "@/lib/api";
import { D, date, dateTime, moneyEGP, readAmount } from "@/lib/format";
import { AmountInput, StillNeeded } from "@app/components/AmountInput";
import { Button, Card, Empty, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { sound } from "@/lib/sound";
import { RecordFormFields, cleanExtra, missingRequired, useRecordForm, type ExtraValues } from "@app/framework/forms";
import { PaySourceSelect, sourceFields } from "@app/components/PaySourceSelect";
import { useAuth } from "@/stores/auth";
import { ExcelActions } from "@app/components/ExcelActions";
import { ImportDialog } from "@app/components/import/ImportDialog";
import { InactiveBalancesNotice } from "@app/components/InactiveBalancesNotice";
import { SampleTag } from "@app/components/SampleTag";
import { countForm, type CountForms } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useWriteOnce } from "@app/lib/writeOnce";
import "../purchasesStrings";

type SupplierType = "supplier" | "manufacturer" | "distributor" | "service";

interface Supplier {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  name: string;
  phone: string | null;
  email?: string | null;
  tax_id?: string | null;
  address?: string | null;
  /** "person": someone a module owes (a doctor's share), kept by its own screen. Here he is only paid. */
  type?: SupplierType | "person";
  notes?: string | null;
  extra?: ExtraValues;
  balance: string;
  is_active: boolean;
}

const SUPPLIER_TYPES: { value: SupplierType; label: string }[] = [
  { value: "supplier", label: "مورد" },
  { value: "manufacturer", label: "مصنع" },
  { value: "distributor", label: "موزع" },
  { value: "service", label: "خدمات" },
];
const EMPTY_FORM = { name: "", phone: "", email: "", tax_id: "", address: "", type: "supplier" as SupplierType, notes: "" };

/** A line of GET /suppliers/{id}/ledger: debit = an amount we owe them, credit = a payment to them
 * (or a return); `balance` is what we owe after it. */
interface LedgerEntry {
  id: string;
  date: string;
  type: "debit" | "credit";
  amount: string;
  balance: string;
  reference_doc: string | null;
  notes: string | null;
  safe_name: string | null;
  wallet_name: string | null;
  /** Of a branch the user doesn't see: the amount counts in the balance, but nothing says what it was. */
  other_branch?: boolean;
}

interface LedgerPage {
  items: LedgerEntry[];
  total: number;
  pages: number;
}

/** GET /suppliers/summary: the cards, over every supplier of the search; stopped suppliers'
 * open balances count in what we owe. */
interface Summary {
  total: number;
  due_count: number;
  total_payables: string;
  settled_count: number;
  owes_us_count: number;
  owes_us: string;
  inactive_with_balance: number;
  inactive_balance: string;
}

const LEDGER_PAGE = 50;

/** Who owes whom, in one word: below zero we paid more than we owed. */
function accountState(s: { balance: string }): { word: string; tone: "due" | "info" | "success" } {
  const balance = D(s.balance || "0");
  return balance.gt(0) ? { word: "علينا ليه", tone: "due" } : balance.lt(0) ? { word: "لينا عنده", tone: "info" } : { word: "خالص", tone: "success" };
}

const OWED_OF: CountForms = ["ليهم فلوس من مورد واحد", "ليهم فلوس من موردين", "ليهم فلوس من {n} موردين", "ليهم فلوس من {n} مورد"];

export default function SuppliersPage() {
  const { t, tf, lang } = useErpText();
  const qc = useQueryClient();
  const { can } = useAuth();
  // Suppliers are managed with "purchases"; payments and charges on their accounts need "finance".
  const canManage = can("purchases");
  const canPay = can("finance");
  const [search, setSearch] = useState("");
  // The supplier form: "new", the supplier being edited, or closed.
  const [formFor, setFormFor] = useState<"new" | Supplier | null>(null);
  const creating = formFor !== null;
  const editing = formFor && formFor !== "new" ? formFor : null;
  const [form, setForm] = useState(EMPTY_FORM);
  const [extra, setExtra] = useState<ExtraValues>({});
  const layout = useRecordForm("supplier");
  const missing = missingRequired(layout.data, extra);
  const [ledgerFor, setLedgerFor] = useState<Supplier | null>(null);
  const [ledgerPage, setLedgerPage] = useState(1);
  const [txFor, setTxFor] = useState<Supplier | null>(null);
  const [txAmount, setTxAmount] = useState("");
  const [txType, setTxType] = useState<"credit" | "debit">("credit");
  const [txSource, setTxSource] = useState("");
  const [txNotes, setTxNotes] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const [inactiveOwing, setInactiveOwing] = useState(false);
  const [importing, setImporting] = useState(false);

  const list = useQuery({
    queryKey: ["suppliers", search, showInactive, inactiveOwing, canPay],
    queryFn: async () => {
      const res = await api.get<{ items: Supplier[] } | Supplier[]>("/suppliers", {
        search: search.trim() || undefined,
        include_inactive: showInactive ? "true" : undefined,
        inactive_with_balance: inactiveOwing ? "true" : undefined,
        people: canPay ? "true" : undefined,
      });
      return Array.isArray(res) ? res : res.items ?? [];
    },
  });
  const summary = useQuery({
    queryKey: ["suppliers", "summary", search, showInactive, canPay],
    queryFn: () => api.get<Summary>("/suppliers/summary", {
      search: search.trim() || undefined, include_inactive: showInactive ? "true" : undefined, people: canPay ? "true" : undefined,
    }),
  });

  const ledger = useQuery({
    queryKey: ["supplier-ledger", ledgerFor?.id, ledgerPage],
    queryFn: () => api.get<LedgerPage>(`/suppliers/${ledgerFor!.id}/ledger`,
                                       { page: ledgerPage, page_size: LEDGER_PAGE, newest_first: "true" }),
    enabled: !!ledgerFor,
  });

  const { toast } = useToast();

  const owed = (s: { balance: string }) => D(s.balance || "0").gt(0);
  const balance = (s: { balance: string }) => <Money value={D(s.balance || "0").abs().toNumber()} className={owed(s) ? "text-destructive-ink" : "text-muted-foreground"} />;
  const openLedger = (s: Supplier) => { sound.click(); setLedgerFor(s); setLedgerPage(1); };
  const openTx = (s: Supplier) => {
    sound.click();
    setLedgerFor(null);
    tx.reset();
    setTxFor(s);
    setTxAmount(owed(s) ? s.balance : "");
    setTxType("credit"); // a payment lowers what we owe
  };
  const edits = (s: Supplier) => canManage && s.type !== "person";
  /** On its row, and beside the title of an opened one, where what it opens takes the statement's place. */
  const rowMenu = (s: Supplier) => (edits(s) || canPay && !owed(s)) && (
    <RowMenu label={tf("إجراءات {name}", { name: s.name })}>
      <DropdownMenuGroup>
        {canPay && !owed(s) && <DropdownMenuItem onClick={() => openTx(s)}><HandCoins /> {t("حركة حساب")}</DropdownMenuItem>}
        {edits(s) && <DropdownMenuItem onClick={() => { setLedgerFor(null); openForm(s); }}><Pencil /> {t("تعديل")}</DropdownMenuItem>}
      </DropdownMenuGroup>
      {edits(s) && <>
        <DropdownMenuSeparator />
        <DropdownMenuGroup>
          <DropdownMenuItem disabled={setActive.isPending} onClick={() => { setLedgerFor(null); setActive.mutate(s); }}><Power /> {s.is_active ? t("إيقاف") : t("تفعيل")}</DropdownMenuItem>
        </DropdownMenuGroup>
      </>}
    </RowMenu>
  );

  const openForm = (target: "new" | Supplier) => {
    sound.click();
    setFormFor(target);
    if (target === "new") {
      setForm(EMPTY_FORM);
      setExtra({});
    } else {
      setForm({ name: target.name, phone: target.phone ?? "", email: target.email ?? "", tax_id: target.tax_id ?? "",
                address: target.address ?? "", type: (target.type as SupplierType) ?? "supplier", notes: target.notes ?? "" });
      setExtra(target.extra ?? {});
    }
  };

  const create = useMutation({
    mutationFn: () => {
      const body = {
        name: form.name, phone: form.phone || null, email: form.email.trim() || null, tax_id: form.tax_id.trim() || null,
        address: form.address.trim() || null, type: form.type, notes: form.notes.trim() || null, extra: cleanExtra(extra),
      };
      return editing ? api.put(`/suppliers/${editing.id}`, body) : api.post("/suppliers", body);
    },
    onSuccess: () => {
      sound.success();
      toast("success", editing ? "حُفظت بيانات المورد" : "تمت إضافة المورد بنجاح");
      setFormFor(null);
      setForm(EMPTY_FORM);
      setExtra({});
      qc.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: () => sound.error(),
  });

  const txNeeds = [!readAmount(txAmount, 2)?.gt(0) && "المبلغ", txType === "credit" && !txSource && "دُفع من"].filter(Boolean) as string[];
  const tx = useWriteOnce({
    mutationFn: (_: void, once) =>
      once.post(`/suppliers/${txFor!.id}/transactions`, {
        amount: readAmount(txAmount, 2)!.toFixed(2),
        type: txType,
        notes: txNotes.trim() || null,
        ...(txType === "credit" ? sourceFields(txSource) : {}),
      }),
    onSuccess: () => {
      sound.success();
      setTxFor(null);
      setTxAmount("");
      setTxSource("");
      setTxNotes("");
      qc.invalidateQueries({ queryKey: ["safes"] });
      qc.invalidateQueries({ queryKey: ["wallets"] });
      toast("success", "تم تسجيل حركة الحساب بنجاح");
      qc.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: () => sound.error(),
  });

  const setActive = useMutation({
    mutationFn: (s: Supplier) => api.post(`/suppliers/${s.id}/${s.is_active ? "deactivate" : "activate"}`),
    onSuccess: (_d, s) => {
      sound.success();
      toast("success", s.is_active ? "تم إيقاف المورد" : "تمت إعادة تفعيل المورد");
      qc.invalidateQueries({ queryKey: ["suppliers"] });
    },
    onError: (e) => {
      sound.error();
      toast("error", (e as Error).message);
    },
  });

  // Calculate Accounts Payable (AP) KPIs
  // Over every supplier of the search (not the loaded page), stopped ones' open balances included.
  const suppliers = list.data ?? [];
  const sum = summary.data;
  const totalPayables = sum ? sum.total_payables : "0";
  const dueCount = sum?.due_count ?? 0;
  const settledCount = sum?.settled_count ?? 0;
  const totalSuppliers = sum?.total ?? 0;
  const listed = totalSuppliers + (showInactive ? 0 : sum?.inactive_with_balance ?? 0);

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title={t("الموردون")}
        actions={canManage && (
          <>
            <ExcelActions list="suppliers" onImport={() => setImporting(true)}
                          params={{ search: search.trim() || undefined, include_inactive: String(showInactive), inactive_with_balance: String(inactiveOwing) }} />
            <Button onClick={() => openForm("new")} className="font-semibold"><Plus className="size-4" /> {t("مورد جديد")}</Button>
          </>
        )}
      />
        <ImportDialog open={importing} onClose={() => setImporting(false)} path="/suppliers/import" entity="suppliers"
                      noun={["الموردين", "Suppliers"]} onImported={() => qc.invalidateQueries({ queryKey: ["suppliers"] })} />

      <ListSummary figures={[{ label: t("المستحق للموردين"), value: sum ? <Money value={Number(totalPayables)} /> : "—" }]}
                   notes={sum && [<><Num value={dueCount} /> {tf(OWED_OF[countForm(listed)], { n: listed })}</>,
                     sum.owes_us_count > 0 && <>{t("لينا عند موردين")} <Money value={Number(sum.owes_us)} /></>]} />
      <div className="grid grid-cols-2 gap-3 max-md:hidden sm:grid-cols-4">
        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">{t("المستحق للموردين")}</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-destructive-ink">
            {moneyEGP(totalPayables)}
          </p>
          <p className="mt-1 text-[10px] text-muted-foreground/80">{t("لسه ما اتدفعش")}</p>
        </Card>

        <Card className={`p-4 ${dueCount > 0 ? "border-amber-500/40 bg-amber-500/5 dark:bg-amber-500/10" : ""}`}>
          <p className="text-[11px] font-medium text-muted-foreground">{t("موردين ليهم فلوس")}</p>
          <div className="mt-1 flex items-baseline gap-1.5">
            <p className={`num text-xl font-bold tracking-tight ${dueCount > 0 ? "text-amber-600 dark:text-amber-400" : "text-foreground"}`}>
              {dueCount}
            </p>
            <span className="text-[11px] text-muted-foreground">
              {t("من أصل")} <span className="num font-semibold">{totalSuppliers + (sum && !showInactive ? sum.inactive_with_balance : 0)}</span>
            </span>
          </div>
          <p className="mt-1 text-[10px] text-muted-foreground/80">{t("محتاجين سداد")}</p>
        </Card>

        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">{t("حسابات خالصة")}</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-emerald-600 dark:text-emerald-400">
            {settledCount}
          </p>
          <p className="mt-1 flex items-center gap-1 text-[10px] text-emerald-600/80 dark:text-emerald-400/80 font-medium">
            <CheckCircle2 className="size-3 text-emerald-500" />
            {t("محدش عليه حاجة للتاني")}
          </p>
          {!!sum?.owes_us_count && <p className="mt-1 text-[10px] text-muted-foreground">{t("لينا عند موردين")} <Money value={Number(sum.owes_us)} /></p>}
        </Card>

        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">{t("كل الموردين")}</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-foreground">
            {totalSuppliers}
          </p>
          <p className="mt-1 text-[10px] text-muted-foreground/80">{t(showInactive ? "مع الموقوفين" : "النشطون فقط")}</p>
        </Card>
      </div>

      <ListFilters active={showInactive ? 1 : 0}
                   search={<SearchField value={search} onChange={setSearch} placeholder={t("اسم المورد أو رقم الهاتف")} />}>
        <label className="col-span-2 flex items-center gap-2 text-sm text-muted-foreground max-md:min-h-11 md:h-9">
          <input type="checkbox" className="size-4 max-md:size-5" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
          {t("إظهار الموردين الموقوفين")}
        </label>
      </ListFilters>
      {sum && (
        <InactiveBalancesNotice count={sum.inactive_with_balance} total={sum.inactive_balance} noun="مورد" showing={inactiveOwing}
                                onShow={() => setInactiveOwing(true)} onClear={() => setInactiveOwing(false)} />
      )}

      {/* Suppliers List Table */}
      {list.isLoading ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="جارٍ التحميل">
          <Skeleton className="h-10 w-full rounded-lg" />
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-12 w-full rounded-lg" />
          ))}
        </div>
      ) : list.isError ? (
        <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
      ) : suppliers.length === 0 ? (
        search ? <Empty text={t("لا يوجد موردون مطابقون")} hint={t("جرّب البحث بكلمة أخرى")} /> : (
          <Empty text={t("لسه مفيش موردين")} hint={t("ضيف أول مورد، أو هات مورّدينك كلهم من ملف Excel.")}
            action={canManage && (
              <div className="flex flex-wrap justify-center gap-2">
                <Button onClick={() => openForm("new")}><Plus className="size-4" /> {t("ضيف أول مورد")}</Button>
                <Button variant="outline" onClick={() => setImporting(true)}><FileSpreadsheet className="size-4" /> {t("استيراد من Excel")}</Button>
              </div>
            )} />
        )
      ) : (
        <ResponsiveList tableFrom={820} table={
          <div className="overflow-x-auto rounded-xl border border-border/80 bg-card shadow-xs">
            <Table>
              <TableHeader>
                <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                  <TableHead className="p-3 text-start"><span className="block min-w-36">{t("المورد")}</span></TableHead>
                  <TableHead className="p-3 text-start">{t("الهاتف")}</TableHead>
                  <TableHead className="p-3 text-start">{t("الرصيد")}</TableHead>
                  <TableHead className="p-3 text-center">{t("الحساب")}</TableHead>
                  <TableHead className="p-3 text-end">{t("الإجراءات")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {suppliers.map((s) => {
                  const { word, tone } = accountState(s);
                  return (
                    <TableRow key={s.id} className="border-b border-border/40 text-xs transition-colors hover:bg-muted/30 last:border-0">
                      <TableCell className="w-full max-w-0 p-3 font-semibold text-foreground">
                        <span className="flex items-center gap-2">
                          <bdi lang={lang(s.name)} title={s.name} className="min-w-0 truncate">{s.name}</bdi>
                          <SampleTag show={s.is_demo} />
                          {s.type === "person" && <StatusBadge status="شخص له مستحقات" label={t("شخص له مستحقات")} tone="secondary" />}
                          {!s.is_active && <StatusBadge status="موقوف" label={t("موقوف")} tone="secondary" />}
                        </span>
                      </TableCell>
                      <TableCell className="p-3 text-muted-foreground"><Num value={s.phone ?? "—"} /></TableCell>
                      <TableCell className="p-3 font-bold">{balance(s)}</TableCell>
                      <TableCell className="p-3 text-center"><StatusBadge status={word} label={t(word)} tone={tone} /></TableCell>
                      <TableCell className="p-3 text-end">
                        <div className="flex items-center justify-end gap-1">
                          <Button variant="ghost" className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground" onClick={() => openLedger(s)}>
                            <FileText className="size-3.5" /> {t("كشف حساب")}
                          </Button>
                          {canPay && owed(s) && (
                            <Button size="sm" className="h-8 gap-1.5 px-2.5 text-xs font-semibold" onClick={() => openTx(s)}>
                              <HandCoins className="size-3.5" /> {t("سداد")}
                            </Button>
                          )}
                          {rowMenu(s)}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        }>
          <ListRows label={t("الموردون")}>
            {suppliers.map((s) => {
              const { word, tone } = accountState(s);
              return (
                <ListRow key={s.id} wholeName title={<span lang={lang(s.name)}>{s.name}</span>} openLabel={`${s.name} · ${t("كشف حساب")}`} onOpen={() => openLedger(s)}
                         amount={tone === "success" ? <span className="text-[13px] font-normal text-muted-foreground">{t(word)}</span> : balance(s)}
                         details={[s.is_demo && <SampleTag show />, s.type === "person" && t("شخص له مستحقات"), s.phone && <Num value={s.phone} />, !s.is_active && t("موقوف")]}
                         aside={owed(s) && canPay ? <RowAction aria-label={tf("سداد لـ {name}", { name: s.name })} onClick={() => openTx(s)}>{t("سداد")}</RowAction>
                           : tone === "info" && t(word)} />
              );
            })}
          </ListRows>
        </ResponsiveList>
      )}

      {/* Create Supplier Dialog */}
      <Modal open={creating} onClose={() => setFormFor(null)} title={editing ? "تعديل بيانات المورد" : "إضافة مورد جديد"}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!create.isPending && form.name && !missing.length) create.mutate();
          }}
          className="flex flex-col gap-4"
        >
          <RecordFormFields
            record="supplier"
            required={["name"]}
            wide={["address", "notes"]}
            extra={extra}
            onExtra={setExtra}
            builtin={{
              name: (
                <Input id="f-supplier-name" autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })}
                       placeholder="مثال: شركة الأهرام للمستلزمات الكهربائية" required />
              ),
              phone: (
                <Input id="f-supplier-phone" className="num text-xs" dir="ltr" placeholder="01112345678" value={form.phone}
                       onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              ),
              email: (
                <Input id="f-supplier-email" type="email" className="text-xs" dir="ltr" maxLength={254} placeholder="name@example.com" value={form.email}
                       onChange={(e) => setForm({ ...form, email: e.target.value })} />
              ),
              tax_id: (
                <Input id="f-supplier-tax_id" className="num text-xs" dir="ltr" maxLength={64} value={form.tax_id}
                       onChange={(e) => setForm({ ...form, tax_id: e.target.value })} />
              ),
              address: <Input id="f-supplier-address" maxLength={500} value={form.address} onChange={(e) => setForm({ ...form, address: e.target.value })} />,
              type: (
                <Select id="f-supplier-type" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value as SupplierType })}>
                  {SUPPLIER_TYPES.map((x) => <option key={x.value} value={x.value}>{x.label}</option>)}
                </Select>
              ),
              notes: <Input id="f-supplier-notes" maxLength={2000} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />,
            }}
          />
          {missing.length > 0 && <p className="text-xs text-muted-foreground">حقول مطلوبة: {missing.join("، ")}</p>}

          {create.isError && <ErrorBox message={(create.error as Error).message} />}

          <Button
            type="submit"
            className="w-full h-10 font-bold"
            disabled={create.isPending || !form.name.trim() || missing.length > 0}
          >
            {create.isPending ? <Spinner /> : "حفظ المورد"}
          </Button>
        </form>
      </Modal>

      {/* Record Transaction / Payment Dialog */}
      <Modal
        open={!!txFor}
        onClose={() => setTxFor(null)}
        title={`حركة حساب المورد — ${txFor?.name ?? ""}`}
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!tx.isPending && !txNeeds.length) tx.mutate();
          }}
          className="flex flex-col gap-4"
        >
          <div className="rounded-xl border border-border/80 bg-muted/30 p-3 text-xs">
            <span className="text-muted-foreground">الرصيد القائم الحالي: </span>
            <strong className="num text-sm font-bold text-destructive-ink">
              {moneyEGP(txFor?.balance ?? 0)}
            </strong>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-xs font-semibold text-foreground">
                نوع الحركة
              </label>
              <Select
                value={txType}
                onChange={(e) => setTxType(e.target.value as any)}
                className="h-10 text-xs font-medium"
              >
                <option value="credit">سداد دفعة للمورد (يخفّض المستحق)</option>
                <option value="debit">مبلغ مستحق للمورد (فاتورة أو رصيد افتتاحي، يزيد المستحق)</option>
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-semibold text-foreground">
                المبلغ (ج.م) *
              </label>
              <AmountInput autoFocus className="text-lg font-bold" positive placeholder="0.00" value={txAmount} onChange={setTxAmount} required />
            </div>
          </div>

          {txType === "credit" && (
            <div>
              <label htmlFor="tx-source" className="mb-1.5 block text-xs font-semibold text-foreground">
                دُفع من *
              </label>
              <PaySourceSelect id="tx-source" value={txSource} onChange={setTxSource} />
            </div>
          )}

          <div>
            <label htmlFor="tx-notes" className="mb-1.5 block text-xs font-semibold text-foreground">ملاحظات</label>
            <Input id="tx-notes" value={txNotes} onChange={(e) => setTxNotes(e.target.value)} />
          </div>

          {tx.isError && <ErrorBox message={(tx.error as Error).message} />}
          <StillNeeded items={txNeeds} />

          <Button
            type="submit"
            className="w-full h-10 font-bold"
            disabled={tx.isPending || txNeeds.length > 0}
          >
            {tx.isPending ? <Spinner /> : "تسجيل الحركة في الحساب"}
          </Button>
        </form>
      </Modal>

      {/* Supplier Account Ledger Dialog */}
      <Modal
        open={!!ledgerFor}
        onClose={() => setLedgerFor(null)}
        title={tf("كشف حساب: {name}", { name: ledgerFor ? `\u2068${ledgerFor.name}\u2069` : "" })}
        wide
      >
        {ledgerFor && (
          <div className="mb-4 flex items-center justify-between gap-3 md:hidden">
            <span className="flex flex-col text-lg font-semibold">
              <span className="text-[13px] font-normal text-muted-foreground">{t(accountState(ledgerFor).word)}</span>
              {balance(ledgerFor)}
            </span>
            <span className="flex items-center gap-1">
              {owed(ledgerFor) && canPay && <Button className="h-11" onClick={() => openTx(ledgerFor)}><HandCoins className="size-4" /> {t("سداد")}</Button>}
              {rowMenu(ledgerFor)}
            </span>
          </div>
        )}
        {ledger.isLoading ? (
          <div className="grid place-items-center p-8">
            <Spinner />
          </div>
        ) : ledger.isError ? (
          <ErrorBox message={(ledger.error as Error).message} onRetry={() => ledger.refetch()} />
        ) : !ledger.data?.items.length ? (
          <Empty text={t("مفيش حركات لسه")} hint={t("التوريدات والدفعات هتظهر هنا")} />
        ) : (
          <div className="flex flex-col gap-3">
          <ResponsiveList table={<div className="overflow-hidden rounded-xl border border-border/80">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                    <TableHead className="p-3 text-start">{t("التاريخ والوقت")}</TableHead>
                    <TableHead className="p-3 text-start">{t("البيان / الفاتورة")}</TableHead>
                    <TableHead className="p-3 text-start">{t("مستحق للمورد (+)")}</TableHead>
                    <TableHead className="p-3 text-start">{t("اتسدد أو رجع (−)")}</TableHead>
                    <TableHead className="p-3 text-start">{t("الرصيد بعدها")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {ledger.data.items.map((l, i) => (
                    <TableRow
                      key={l.id ?? i}
                      className="border-b border-border/40 text-xs hover:bg-muted/30 last:border-0"
                    >
                      <TableCell className="num p-3 text-xs text-muted-foreground">
                        {dateTime(l.date)}
                      </TableCell>
                      <TableCell className="p-3 font-medium text-foreground">
                        {l.other_branch ? <span className="text-muted-foreground">{t("حركة من فرع تاني")}</span> : l.notes ?? t(l.type === "credit" ? "دفعة" : "مستحق")}
                        {l.reference_doc && <span className="num text-muted-foreground"> — {l.reference_doc}</span>}
                        {(l.safe_name || l.wallet_name) && (
                          <span className="text-muted-foreground"> · من {l.safe_name ?? l.wallet_name}</span>
                        )}
                      </TableCell>
                      <TableCell className="num p-3 font-bold text-destructive-ink">
                        {l.type === "debit" ? moneyEGP(l.amount) : "—"}
                      </TableCell>
                      <TableCell className="num p-3 font-bold text-emerald-600 dark:text-emerald-400">
                        {l.type === "credit" ? moneyEGP(l.amount) : "—"}
                      </TableCell>
                      <TableCell className="p-3 font-bold">{balance(l)}{D(l.balance).lt(0) && <span className="ms-1 text-[11px] font-normal text-muted-foreground">{t(accountState(l).word)}</span>}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>}>
            <ListRows label={t("كشف حساب")}>
              {ledger.data.items.map((l) => (
                <ListRow key={l.id} title={<>{l.other_branch ? t("حركة من فرع تاني") : l.notes ?? t(l.type === "credit" ? "دفعة" : "مستحق")}{l.reference_doc && <> <span className="num font-normal text-muted-foreground">{l.reference_doc}</span></>}{(l.safe_name ?? l.wallet_name) && <> <bdi lang={lang(l.safe_name ?? l.wallet_name)} className="font-normal text-muted-foreground">{l.safe_name ?? l.wallet_name}</bdi></>}</>} wholeName
                         amount={l.type === "credit" ? <Money sign="−" value={Number(l.amount)} className="text-success-ink" /> : <Money sign="+" value={Number(l.amount)} />}
                         details={[<Num value={date(l.date)} />]}
                         aside={<>{t("الرصيد بعدها")} {balance(l)}{D(l.balance).lt(0) && <> {t(accountState(l).word)}</>}</>} />
              ))}
            </ListRows>
          </ResponsiveList>
          {ledger.data.pages > 1 && (
            <div className="flex items-center justify-center gap-3 text-xs">
              <Button variant="outline" size="sm" disabled={ledgerPage <= 1} onClick={() => setLedgerPage(ledgerPage - 1)} aria-label="الأحدث">
                <ChevronRight className="size-4" />
              </Button>
              <span className="num text-muted-foreground">صفحة {ledgerPage} من {ledger.data.pages} ({ledger.data.total} حركة)</span>
              <Button variant="outline" size="sm" disabled={ledgerPage >= ledger.data.pages} onClick={() => setLedgerPage(ledgerPage + 1)} aria-label="الأقدم">
                <ChevronLeft className="size-4" />
              </Button>
            </div>
          )}
          </div>
        )}
      </Modal>
    </div>
  );
}
