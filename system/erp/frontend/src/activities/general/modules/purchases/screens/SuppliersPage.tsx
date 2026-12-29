import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  FileText,
  FileSpreadsheet,
  HandCoins,
  Pencil,
  Plus,
  Power,
  Search,
  Truck,
} from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { Badge } from "@/components/kit/badge";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { api } from "@/lib/api";
import { dateTime, moneyEGP, readAmount } from "@/lib/format";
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
  type?: SupplierType;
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
  inactive_with_balance: number;
  inactive_balance: string;
}

const LEDGER_PAGE = 50;

export default function SuppliersPage() {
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
    queryKey: ["suppliers", search, showInactive, inactiveOwing],
    queryFn: async () => {
      const res = await api.get<{ items: Supplier[] } | Supplier[]>("/suppliers", {
        search: search.trim() || undefined,
        include_inactive: showInactive ? "true" : undefined,
        inactive_with_balance: inactiveOwing ? "true" : undefined,
      });
      return Array.isArray(res) ? res : res.items ?? [];
    },
  });
  const summary = useQuery({
    queryKey: ["suppliers", "summary", search, showInactive],
    queryFn: () => api.get<Summary>("/suppliers/summary", {
      search: search.trim() || undefined, include_inactive: showInactive ? "true" : undefined,
    }),
  });

  const ledger = useQuery({
    queryKey: ["supplier-ledger", ledgerFor?.id, ledgerPage],
    queryFn: () => api.get<LedgerPage>(`/suppliers/${ledgerFor!.id}/ledger`,
                                       { page: ledgerPage, page_size: LEDGER_PAGE, newest_first: "true" }),
    enabled: !!ledgerFor,
  });

  const { toast } = useToast();

  const openForm = (target: "new" | Supplier) => {
    sound.click();
    setFormFor(target);
    if (target === "new") {
      setForm(EMPTY_FORM);
      setExtra({});
    } else {
      setForm({ name: target.name, phone: target.phone ?? "", email: target.email ?? "", tax_id: target.tax_id ?? "",
                address: target.address ?? "", type: target.type ?? "supplier", notes: target.notes ?? "" });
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
  const tx = useMutation({
    mutationFn: () =>
      api.post(`/suppliers/${txFor!.id}/transactions`, {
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

  return (
    <div className="flex flex-col gap-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-border/60 pb-5">
        <div>
          <h1 className="flex items-center gap-2.5 text-2xl font-bold tracking-tight">
            <Truck className="size-6 text-primary" aria-hidden />
            الموردون والالتزامات التجارية (AP)
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            إدارة حسابات الموردين، متابعة التزامات الشراء، وتسجيل دفعات السداد
          </p>
        </div>

        {canManage && (
          <div className="flex flex-wrap items-center gap-2">
            <ExcelActions list="suppliers" onImport={() => setImporting(true)}
                          params={{ search: search.trim() || undefined, include_inactive: String(showInactive), inactive_with_balance: String(inactiveOwing) }} />
            <Button
              onClick={() => {
                openForm("new");
              }}
              className="gap-2 font-semibold"
            >
              <Plus className="size-4" />
              مورد جديد
            </Button>
          </div>
        )}
        <ImportDialog open={importing} onClose={() => setImporting(false)} path="/suppliers/import" entity="suppliers"
                      noun={["الموردين", "Suppliers"]} onImported={() => qc.invalidateQueries({ queryKey: ["suppliers"] })} />
      </div>

      {/* AP Financial Summary Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">إجمالي الالتزامات للموردين</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-destructive-ink">
            {moneyEGP(totalPayables)}
          </p>
          <p className="mt-1 text-[10px] text-muted-foreground/80">مبالغ مستحقة السداد للشركات</p>
        </Card>

        <Card className={`p-4 ${dueCount > 0 ? "border-amber-500/40 bg-amber-500/5 dark:bg-amber-500/10" : ""}`}>
          <p className="text-[11px] font-medium text-muted-foreground">موردون لهم مستحقات</p>
          <div className="mt-1 flex items-baseline gap-1.5">
            <p className={`num text-xl font-bold tracking-tight ${dueCount > 0 ? "text-amber-600 dark:text-amber-400" : "text-foreground"}`}>
              {dueCount}
            </p>
            <span className="text-[11px] text-muted-foreground">
              من أصل <span className="num font-semibold">{totalSuppliers + (sum && !showInactive ? sum.inactive_with_balance : 0)}</span>
            </span>
          </div>
          <p className="mt-1 text-[10px] text-muted-foreground/80">تتطلب تسوية دفعات نقدية</p>
        </Card>

        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">حسابات مسواة بالكامل</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-emerald-600 dark:text-emerald-400">
            {settledCount}
          </p>
          <p className="mt-1 flex items-center gap-1 text-[10px] text-emerald-600/80 dark:text-emerald-400/80 font-medium">
            <CheckCircle2 className="size-3 text-emerald-500" />
            لا توجد مبالغ مستحقة عليهم
          </p>
        </Card>

        <Card className="p-4">
          <p className="text-[11px] font-medium text-muted-foreground">إجمالي الموردين المعتمدين</p>
          <p className="num mt-1 text-xl font-bold tracking-tight text-foreground">
            {totalSuppliers}
          </p>
          <p className="mt-1 text-[10px] text-muted-foreground/80">شركات وتجار جملة مسجلين</p>
        </Card>
      </div>

      {/* Search Bar */}
      <div className="flex flex-wrap items-center gap-3">
      <div className="relative flex-1 rounded-xl border border-border/80 bg-card p-2.5 shadow-xs">
        <Search className="absolute start-5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
        <Input
          placeholder="ابحث باسم المورد أو رقم الهاتف…"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className="ps-10 text-xs border-0 bg-transparent shadow-none focus-visible:ring-0"
        />
        {search && (
          <button
            onClick={() => {
              sound.click();
              setSearch("");
            }}
            className="absolute end-4 top-1/2 -translate-y-1/2 rounded-full p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
            aria-label="مسح البحث"
          >
            ✕
          </button>
        )}
      </div>
      <label className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
        <input type="checkbox" checked={showInactive} onChange={(e) => setShowInactive(e.target.checked)} />
        إظهار الموردين الموقوفين
      </label>
      </div>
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
        search ? <Empty text="لا يوجد موردون مطابقون" hint="جرّب البحث بكلمة أخرى" /> : (
          <Empty text="لسه مفيش موردين" hint="ضيف أول مورد، أو هات مورّدينك كلهم من ملف Excel."
            action={canManage && (
              <div className="flex flex-wrap justify-center gap-2">
                <Button onClick={() => openForm("new")}><Plus className="size-4" /> ضيف أول مورد</Button>
                <Button variant="outline" onClick={() => setImporting(true)}><FileSpreadsheet className="size-4" /> استيراد من Excel</Button>
              </div>
            )} />
        )
      ) : (
        <div className="overflow-hidden rounded-xl border border-border/80 bg-card shadow-xs">
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                  <TableHead className="p-3 text-start">المورد / الشركة</TableHead>
                  <TableHead className="p-3 text-start">الهاتف</TableHead>
                  <TableHead className="p-3 text-start">الرصيد المستحق (دائن)</TableHead>
                  <TableHead className="p-3 text-center">حالة السداد</TableHead>
                  <TableHead className="p-3 text-end">الإجراءات</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {suppliers.map((s) => {
                  const bal = Number(s.balance || 0);
                  const isDue = bal > 0;

                  return (
                    <TableRow
                      key={s.id}
                      className="border-b border-border/40 text-xs transition-colors hover:bg-muted/30 last:border-0"
                    >
                      <TableCell className="p-3 font-semibold text-foreground">
                        <span className="flex items-center gap-2">
                          {s.name}
                          <SampleTag show={s.is_demo} />
                          {!s.is_active && (
                            <Badge variant="secondary" className="h-5 px-1.5 text-[10px]">موقوف</Badge>
                          )}
                        </span>
                      </TableCell>

                      <TableCell className="num p-3 text-xs text-muted-foreground" dir="ltr">
                        {s.phone ?? "—"}
                      </TableCell>

                      <TableCell className="num p-3 font-bold">
                        <span className={isDue ? "text-destructive-ink" : "text-muted-foreground"}>
                          {moneyEGP(s.balance)}
                        </span>
                      </TableCell>

                      <TableCell className="p-3 text-center">
                        {isDue ? (
                          <Badge variant="warning" className="h-5 gap-1 px-2 text-[10px] font-bold">
                            <Clock className="size-3" />
                            مستحق السداد
                          </Badge>
                        ) : (
                          <Badge variant="success" className="h-5 gap-1 px-2 text-[10px] font-semibold">
                            <CheckCircle2 className="size-3" />
                            خالص
                          </Badge>
                        )}
                      </TableCell>

                      <TableCell className="p-3 text-end">
                        <div className="flex items-center justify-end gap-1.5">
                          <Button
                            variant="ghost"
                            className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground"
                            onClick={() => {
                              sound.click();
                              setLedgerFor(s);
                              setLedgerPage(1);
                            }}
                          >
                            <FileText className="size-3.5" />
                            كشف حساب
                          </Button>

                          {canManage && <Button
                            variant="ghost"
                            className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground"
                            onClick={() => openForm(s)}
                            aria-label={`تعديل ${s.name}`}
                          >
                            <Pencil className="size-3.5" />
                            تعديل
                          </Button>}

                          {canManage && <Button
                            variant="ghost"
                            className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground"
                            onClick={() => setActive.mutate(s)}
                            disabled={setActive.isPending}
                            aria-label={s.is_active ? `إيقاف ${s.name}` : `تفعيل ${s.name}`}
                          >
                            <Power className="size-3.5" />
                            {s.is_active ? "إيقاف" : "تفعيل"}
                          </Button>}

                          {!canPay ? null : isDue ? (
                            <Button
                              size="sm"
                              className="h-8 gap-1.5 px-2.5 text-xs font-semibold shadow-xs"
                              onClick={() => {
                                sound.click();
                                setTxFor(s);
                                setTxAmount(bal > 0 ? s.balance : "");
                                setTxType("credit"); // a payment lowers what we owe
                              }}
                            >
                              <HandCoins className="size-3.5" />
                              سداد المستحق
                            </Button>
                          ) : (
                            <Button
                              variant="outline"
                              size="sm"
                              className="h-8 gap-1.5 px-2.5 text-xs text-muted-foreground hover:text-foreground"
                              onClick={() => {
                                sound.click();
                                setTxFor(s);
                                setTxAmount("");
                                setTxType("credit");
                              }}
                            >
                              <HandCoins className="size-3.5" />
                              حركة حساب
                            </Button>
                          )}
                        </div>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        </div>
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
                  {SUPPLIER_TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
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

          <div className="grid grid-cols-2 gap-3">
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
        title={`كشف حساب المورد — ${ledgerFor?.name ?? ""}`}
        wide
      >
        {ledger.isLoading ? (
          <div className="grid place-items-center p-8">
            <Spinner />
          </div>
        ) : ledger.isError ? (
          <ErrorBox message={(ledger.error as Error).message} onRetry={() => ledger.refetch()} />
        ) : !ledger.data?.items.length ? (
          <Empty text="لا توجد حركات مسجلة" hint="لم تتم حركات توريد أو سداد لهذا المورد بعد" />
        ) : (
          <div className="flex flex-col gap-3">
          <div className="overflow-hidden rounded-xl border border-border/80">
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                    <TableHead className="p-3 text-start">التاريخ والوقت</TableHead>
                    <TableHead className="p-3 text-start">البيان / الفاتورة</TableHead>
                    <TableHead className="p-3 text-start">مستحق للمورد (+)</TableHead>
                    <TableHead className="p-3 text-start">مسدد للمورد (−)</TableHead>
                    <TableHead className="p-3 text-start">الرصيد</TableHead>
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
                        {l.other_branch ? <span className="text-muted-foreground">حركة من فرع تاني</span> : l.notes ?? (l.type === "credit" ? "دفعة" : "مستحق")}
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
                      <TableCell className="num p-3 font-bold">{moneyEGP(l.balance)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          </div>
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
