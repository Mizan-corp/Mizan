/**
 * PAGE CONTRACT
 * Page: المبيعات (/sales)
 * User: مدير أو محاسب أو كاشير يراجع الفواتير وعروض الأسعار والمسودات ويتعامل مع حالة واحدة
 * Outcome: الوصول لمستند محدد وتنفيذ إجراء واحد عليه (تأكيد، تعديل، حذف، إلغاء، مرتجع، طباعة، إرسال)
 * Primary information: رقم المستند + تاريخه، العميل، الإجمالي/المتبقي، الحالة
 * Data: كل تصفية (التبويب، التاريخ، البحث) على الخادم قبل التقسيم إلى صفحات (/sales/page مع العدد الكلي)؛
 *       البطاقات من /sales/summary: صافي بعد المرتجعات وبدون الضريبة كما تحسبها التقارير.
 * Permissions: كل إجراء يظهر لمن يملك صلاحيته فقط (lib.ts saleActions)؛ الحذف والإلغاء والمرتجع بعد تأكيد.
 * Required states: loading (skeleton), error (retry), filtered-empty (reset), first-use-empty, populated
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CheckCheck, Download, FilePenLine, MessageCircle, Printer, Receipt, ShoppingCart, Trash2, Undo2, Wallet, XCircle,
} from "lucide-react";
import { api, downloadExport, openPrintDoc } from "@/lib/api";
import { D, dateTime, dayHeading, formatDateTime, formatTime, money, moneyEGP, qty as fq } from "@/lib/format";
import { useDebounced } from "@/lib/useDebounced";
import { ListFilters, ListRow, ListRows, ListSummary, ResponsiveList, RowMenu } from "@/components/app/list";
import { ListState, Money, Num, PageHeader, SearchField, StatCard, StatusBadge, TablePagination, TableShell } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { DropdownMenuGroup, DropdownMenuItem, DropdownMenuSeparator } from "@/components/kit/dropdown-menu";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/kit/sheet";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/kit/tabs";
import { ConfirmDialog, ErrorBox, Input, Modal, Select, useToast } from "@/components/ui";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useCurrentShift } from "../../pos/api";
import type { SaleDetail, SaleRow, SalesPage as Paged, SalesSummary, SaleSource } from "../api";
import { printReceipt } from "@app/lib/documents";
import { fullyReturned, hasReceipt, owedOn, PERM, pagesOf, paymentLabel, returnItems, saleActions, statusLabel } from "../lib";
import "../salesStrings";
import { ConfirmDocumentDialog } from "../components/ConfirmDocumentDialog";
import { InvoiceMessageDialog } from "../components/InvoiceMessageDialog";
import { EditDocumentModal } from "../components/EditDocumentModal";
import { SampleTag } from "@app/components/SampleTag";

type View = "invoices" | "quotations";
type Pending =
  | { kind: "cancel"; sale: SaleRow }
  | { kind: "full-return"; sale: SaleRow }
  | { kind: "partial-return"; sale: SaleRow; items: { product_id: string; qty: string }[] }
  | { kind: "delete"; sale: SaleRow };

/** Everything taken off a document: its lines' discounts and its own. */
const discountTotal = (d: SaleDetail) => (d.items ?? []).reduce((s, i) => s.plus(D(i.discount)), D(d.discount_amount));

/** A document's status, with what is left to pay when that is a part of it. */
function SaleStatus({ sale }: { sale: SaleRow }) {
  const { t, tf } = useErpText();
  const status = statusLabel(sale), owed = owedOn(sale);
  const unpaid = tf("متبقي {amount}", { amount: money(owed) });
  if (status === "متبقي") return <StatusBadge status={status} label={D(owed).eq(sale.net_total) ? t(status) : unpaid} />;
  return (
    <span className="inline-flex flex-wrap justify-end gap-1">
      <StatusBadge status={status} label={t(status)} />
      {D(owed).gt(0) && <StatusBadge status="متبقي" label={unpaid} />}
    </span>
  );
}

/** The status in a phone's list: plain words, so that what is still owed is all that stands out. */
function QuietStatus({ sale }: { sale: SaleRow }) {
  const { t, tf } = useErpText();
  const status = statusLabel(sale), owed = owedOn(sale);
  if (!D(owed).gt(0)) return t(status);
  return <StatusBadge status="متبقي" tone="warning" label={D(owed).eq(sale.net_total) ? t("متبقي") : tf("متبقي {amount}", { amount: fq(owed) })} />;
}

/** Ways of paying a phone's row leaves out: the usual one, a sale on credit (its status says so) and none. */
const USUAL = new Set(["نقدي", "آجل", "—"]);

/** The page's sales, newest first as they come, under the day each was made. */
function byDay(rows: SaleRow[]): [string, SaleRow[]][] {
  const days = new Map<string, SaleRow[]>();
  for (const r of rows) {
    const day = dayHeading(r.created_at);
    days.set(day, [...(days.get(day) ?? []), r]);
  }
  return [...days];
}

export default function SalesPage() {
  const { t, tf, lang, en } = useErpText();
  const qc = useQueryClient();
  const { toast } = useToast();
  const can = useAuth((s) => s.can);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const { tenantTo } = useTenantNav();
  const { branchId } = useBranch();
  const [searchInput, setSearchInput] = useState("");
  const search = useDebounced(searchInput.trim());
  const [view, setView] = useState<View>("invoices");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [source, setSource] = useState<SaleSource | "">("");
  const [detailId, setDetailId] = useState<string | null>(null);
  const [returnQty, setReturnQty] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState<SaleRow | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [messageFor, setMessageFor] = useState<Pick<SaleRow, "id" | "invoice_number"> | null>(null);
  const [returned, setReturned] = useState<{ id: string; number: string } | null>(null);

  useEffect(() => setPage(1), [search, view, from, to, source]);
  useEffect(() => setReturnQty({}), [detailId]);

  const period = { from_date: from || undefined, to_date: to || undefined, source: source || undefined };
  const filters = { search: search || undefined, ...period };
  const list = useQuery({
    queryKey: ["sales", "page", view, page, pageSize, filters],
    queryFn: () => api.get<Paged>("/sales/page", { kind: view, page, page_size: pageSize, ...filters }),
    placeholderData: keepPreviousData,
  });
  const summary = useQuery({
    queryKey: ["sales-summary", period],
    queryFn: () => api.get<SalesSummary>("/sales/summary", period),
  });
  const detail = useQuery({
    queryKey: ["sale", detailId],
    queryFn: () => api.get<SaleDetail>(`/sales/${detailId}`),
    enabled: !!detailId,
  });

  // Selling needs an open shift: with no sales yet and none open, that is the next step.
  const noSales = view === "invoices" && list.data?.items.length === 0;
  const shift = useCurrentShift(noSales && can("pos") && can("shifts") ? branchId : null);
  const startAtShift = noSales && shift.isSuccess && !shift.data;

  const refresh = () => {
    for (const key of ["sales", "sale", "sales-summary", "shift", "customers"]) qc.invalidateQueries({ queryKey: [key] });
  };
  const onFail = (e: unknown) => toast("error", (e as Error).message);

  const act = useMutation({
    mutationFn: async (p: Pending): Promise<{ doc_number?: string; sale_id?: string; detail?: string } | undefined> => {
      const id = p.sale.id;
      if (p.kind === "cancel") return api.put(`/sales/${id}/cancel`);
      if (p.kind === "full-return") return api.post(`/sales/${id}/return`);
      if (p.kind === "partial-return") return api.post(`/sales/${id}/partial-return`, { items: p.items });
      await api.del(`/sales/${id}`);
      return undefined;
    },
    onSuccess: (res, p) => {
      const msg = p.kind === "cancel" ? "تم إلغاء الفاتورة"
        : p.kind === "delete" ? `حُذف ${p.sale.status === "quotation" ? "عرض السعر" : "المستند"} ${p.sale.invoice_number}`
        : res?.doc_number ? `تم تسجيل المرتجع ${res.doc_number}` : "تم تسجيل المرتجع";
      toast("success", msg);
      if (res?.doc_number && res.sale_id) setReturned({ id: res.sale_id, number: res.doc_number });
      if (p.kind === "partial-return") setReturnQty({});
      setPending(null);
      refresh();
    },
    onError: (e) => {
      setPending(null);
      onFail(e);
    },
  });

  const exportExcel = () => {
    downloadExport("/export/sales", { from_date: from || undefined, to_date: to || undefined }, "sales.xlsx").catch(onFail);
  };
  function downloadPdf(row: Pick<SaleRow, "id" | "invoice_number">) {
    downloadExport(`/invoices/${row.id}/pdf`, undefined, `invoice-${row.invoice_number}.pdf`).catch(onFail);
  }

  const rows = list.data?.items ?? [];
  const pages = pagesOf(list.data?.total ?? 0, pageSize);
  const filtered = !!(search || from || to || source);
  const s = summary.data;
  const d = detail.data;
  const dActions = d ? saleActions(d, can) : null;
  const returnTyped = returnItems(returnQty);
  // The dialogs open over the page, not over the detail sheet: the sheet closes first.
  const fromSheet = (open: () => void) => { setDetailId(null); open(); };
  const pendingItems = pending?.kind === "partial-return" ? pending.items : [];
  const delivery = Number(pending?.sale.delivery_fee ?? 0) > 0;
  const refund = pending?.sale.payment_method === "cod" ? "ويُخصم المبلغ من المطلوب تحصيله عند الاستلام" : "ويُرد النقدي من درج ورديتك المفتوحة في فرع الفاتورة";

  const pendingText: Record<Pending["kind"], { title: string; message: string; label: string }> = {
    cancel: {
      title: `إلغاء الفاتورة ${pending?.sale.invoice_number ?? ""}`,
      message: "يعود المخزون، ويُرد المبلغ من درج ورديتك أو المحفظة أو يُخصم من حساب العميل، وتُعكس القيود. لا يمكن التراجع عن الإلغاء.",
      label: "إلغاء الفاتورة",
    },
    "full-return": {
      title: `مرتجع ${pending && Number(pending.sale.returns_total ?? 0) > 0 ? "باقي" : "كامل"} للفاتورة ${pending?.sale.invoice_number ?? ""}`,
      message: `يُسجَّل مستند مرتجع بكل ما لم يُرتجع بعد${delivery ? " ومعه رسوم التوصيل" : ""}، ويعود المخزون، ${refund}.`,
      label: "تسجيل المرتجع",
    },
    "partial-return": {
      title: `مرتجع جزئي للفاتورة ${pending?.sale.invoice_number ?? ""}`,
      message: `يُسجَّل مرتجع بـ ${pendingItems.length} ${pendingItems.length === 1 ? "صنف" : "أصناف"} (${pendingItems.map((i) => i.qty).join(" + ")} وحدة)، ${refund}.${delivery ? " رسوم التوصيل لا تُرد مع المرتجع الجزئي." : ""}`,
      label: "تسجيل المرتجع",
    },
    delete: {
      title: `حذف ${pending?.sale.status === "quotation" ? "عرض السعر" : "المسودة"} ${pending?.sale.invoice_number ?? ""}`,
      message: "يُحذف المستند نهائياً. لم يُخصم به مخزون ولم يُدفع به مال.",
      label: "حذف",
    },
  };

  const customer = (inv: SaleRow) => inv.customer_name ? <bdi lang={lang(inv.customer_name)}>{inv.customer_name}</bdi> : t("عميل نقدي");
  const rowMenu = (inv: SaleRow) => {
    const a = saleActions(inv, can);
    return (
      <RowMenu label={tf("إجراءات {number}", { number: inv.invoice_number })}>
        <DropdownMenuGroup>
          <DropdownMenuItem onClick={() => setDetailId(inv.id)}>عرض التفاصيل</DropdownMenuItem>
          <DropdownMenuItem onClick={() => openPrintDoc(`/print/sale/${inv.id}`).catch(onFail)}>
            <Printer /> طباعة A4
          </DropdownMenuItem>
          {hasReceipt(inv) && (
            <DropdownMenuItem onClick={() => printReceipt(inv.id)}><Receipt /> طباعة إيصال</DropdownMenuItem>
          )}
          <DropdownMenuItem onClick={() => downloadPdf(inv)}><Download /> تحميل PDF</DropdownMenuItem>
          {a.message && (
            <DropdownMenuItem onClick={() => setMessageFor(inv)}><MessageCircle /> ابعتها واتساب</DropdownMenuItem>
          )}
        </DropdownMenuGroup>
        {(a.confirm || a.edit || a.remove) && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              {a.confirm && (
                <DropdownMenuItem onClick={() => setConfirming(inv)}>
                  <CheckCheck /> {inv.status === "quotation" ? "تحويل لفاتورة" : "تأكيد المسودة"}
                </DropdownMenuItem>
              )}
              {a.edit && <DropdownMenuItem onClick={() => setEditingId(inv.id)}><FilePenLine /> تعديل</DropdownMenuItem>}
              {a.remove && (
                <DropdownMenuItem variant="destructive" onClick={() => setPending({ kind: "delete", sale: inv })}>
                  <Trash2 /> حذف
                </DropdownMenuItem>
              )}
            </DropdownMenuGroup>
          </>
        )}
        {(a.returnSale || a.cancel) && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              {a.returnSale && (
                <DropdownMenuItem onClick={() => setPending({ kind: "full-return", sale: inv })}>
                  <Undo2 /> {Number(inv.returns_total ?? 0) > 0 ? "إرجاع المتبقي" : "مرتجع كامل"}
                </DropdownMenuItem>
              )}
              {a.cancel && (
                <DropdownMenuItem variant="destructive" onClick={() => setPending({ kind: "cancel", sale: inv })}>
                  <XCircle /> إلغاء الفاتورة
                </DropdownMenuItem>
              )}
            </DropdownMenuGroup>
          </>
        )}
      </RowMenu>
    );
  };

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="المبيعات"
        actions={
          <div className="flex items-center gap-2">
            {can(PERM.export) && (
              <>
                <Button variant="outline" size="sm" className="gap-1.5 text-xs max-md:hidden" onClick={exportExcel}>
                  <Download className="size-3.5" />
                  تصدير
                </Button>
                <div className="md:hidden">
                  <RowMenu label={t("المزيد")}>
                    <DropdownMenuGroup><DropdownMenuItem onClick={exportExcel}><Download /> تصدير Excel</DropdownMenuItem></DropdownMenuGroup>
                  </RowMenu>
                </div>
              </>
            )}
            {can("pos") && (
              <Button nativeButton={false} render={<Link to="/pos" />} size="sm" className="gap-1.5 text-xs font-bold shadow-xs">
                <ShoppingCart className="size-3.5" />
                <span>فاتورة جديدة</span>
              </Button>
            )}
          </div>
        }
      />

      {s && (
        <ListSummary figures={[{ label: "صافي المبيعات", value: <Money value={Number(s.net_sales)} /> },
                               ...(Number(s.outstanding) ? [{ label: "متبقي على العملاء", value: <Money value={Number(s.outstanding)} /> }] : [])]}
                     note={<>
                       <Num value={s.invoice_count} /> فاتورة
                       {Number(s.returns_total) > 0 && <> · مرتجعات <Money value={Number(s.returns_total)} /></>}
                       {Number(s.delivery_sales) > 0 && <> · منها توصيل <Money value={Number(s.delivery_sales)} /></>}
                     </>} />
      )}
      <div className={`gap-4 md:grid md:grid-cols-2 lg:grid-cols-4 ${s ? "hidden" : "grid"}`}>
        {summary.isLoading ? (
          Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-24 rounded-xl" />)
        ) : summary.isError ? (
          <div className="md:col-span-2 lg:col-span-4">
            <ErrorBox message={(summary.error as Error).message} onRetry={() => summary.refetch()} />
          </div>
        ) : s && (
          <>
            <StatCard label="صافي المبيعات" value={<Money value={Number(s.net_sales)} />} icon={Receipt}
                      hint={Number(s.delivery_sales) ? <>منها توصيل <Money value={Number(s.delivery_sales)} /></> : "بعد المرتجعات ودون ضريبة القيمة المضافة"} />
            <StatCard label="المرتجعات" value={<Money value={Number(s.returns_total)} />} icon={Undo2}
                      hint={<><Num value={s.returns_count} /> مستند مرتجع</>} />
            <StatCard label="مستحقات آجلة" value={<Money value={Number(s.outstanding)} />} icon={Wallet} tone="warning"
                      hint="المتبقي على فواتير الآجل" />
            <StatCard label="عدد الفواتير" value={<Num value={s.invoice_count} />} icon={CheckCheck}
                      hint={<><Num value={s.quotation_count} /> عرض سعر · <Num value={s.draft_count} /> مسودة</>} />
          </>
        )}
      </div>

      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-end">
        <ListFilters active={[from, to, source].filter(Boolean).length}
                     search={<SearchField value={searchInput} onChange={setSearchInput} placeholder="رقم المستند أو اسم العميل" />}>
          <div>
            <label htmlFor="sales-from" className="mb-1 block text-xs font-medium text-muted-foreground">من تاريخ</label>
            <Input id="sales-from" type="date" className="max-md:h-11 md:w-40" value={from} onChange={(e) => setFrom(e.target.value)} />
          </div>
          <div>
            <label htmlFor="sales-to" className="mb-1 block text-xs font-medium text-muted-foreground">إلى تاريخ</label>
            <Input id="sales-to" type="date" className="max-md:h-11 md:w-40" value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
          <div>
            <label htmlFor="sales-source" className="mb-1 block text-xs font-medium text-muted-foreground">المصدر</label>
            <Select id="sales-source" className="max-md:h-11 md:w-32" value={source} onChange={(e) => setSource(e.target.value as SaleSource | "")}>
              <option value="">الكل</option>
              <option value="till">المحل</option>
              <option value="website">الموقع</option>
            </Select>
          </div>
        </ListFilters>
        <Tabs value={view} onValueChange={(v) => setView(v as View)}>
          <TabsList className="max-md:h-13! max-md:w-full max-md:justify-start max-md:rounded-none max-md:border-b max-md:bg-transparent max-md:p-0 max-md:*:h-full max-md:*:flex-none max-md:*:rounded-none max-md:*:border-0 max-md:*:px-3 max-md:*:shadow-none! max-md:*:data-active:border-b-2 max-md:*:data-active:border-foreground max-md:*:data-active:bg-transparent!">
            <TabsTrigger value="invoices">الفواتير</TabsTrigger>
            <TabsTrigger value="quotations">عروض الأسعار والمسودات</TabsTrigger>
          </TabsList>
        </Tabs>
      </div>

      <ListState
        status={list.isLoading ? "loading" : list.isError ? "error" : "ready"}
        isEmpty={rows.length === 0}
        onRetry={() => list.refetch()}
        emptyIcon={Receipt}
        emptyTitle={filtered ? "لا توجد نتائج" : view === "invoices" ? "لسه مفيش مبيعات" : "لا توجد عروض أسعار أو مسودات"}
        emptyDescription={filtered ? "لا توجد مستندات تطابق البحث أو الفترة — وسّع التصفية أو امسحها." : view === "invoices" && startAtShift ? "افتح وردية، وأول بيعة من الكاشير هتظهر هنا." : "ستظهر المستندات هنا بمجرد تسجيلها من نقطة البيع."}
        emptyAction={filtered ? (
          <Button variant="outline" onClick={() => { setSearchInput(""); setFrom(""); setTo(""); setSource(""); }}>مسح التصفية</Button>
        ) : startAtShift ? (
          <Button nativeButton={false} render={<Link to={tenantTo("/shifts")} />}>افتح وردية</Button>
        ) : can("pos") ? (
          <Button nativeButton={false} render={<Link to={tenantTo("/pos")} />}>
            <ShoppingCart data-icon="inline-start" />
            ابدأ البيع
          </Button>
        ) : undefined}
      >
        <ResponsiveList table={
          <TableShell>
            <Table>
              <TableHeader>
                <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                  <TableHead className="w-[180px] whitespace-nowrap">المستند والتاريخ</TableHead>
                  <TableHead>العميل</TableHead>
                  <TableHead className="hidden lg:table-cell">طريقة الدفع</TableHead>
                  <TableHead className="hidden xl:table-cell">بواسطة</TableHead>
                  <TableHead>الإجمالي</TableHead>
                  <TableHead>الحالة</TableHead>
                  <TableHead className="w-12 text-center"><span className="sr-only">إجراءات</span></TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((inv) => (
                  <TableRow key={inv.id} className="cursor-pointer" onClick={() => setDetailId(inv.id)}>
                    <TableCell className="w-[180px] whitespace-nowrap">
                      <div className="flex flex-col gap-0.5">
                        <span className="flex items-center gap-1.5">
                          <span className="num font-bold text-foreground">{inv.invoice_number}</span>
                          <SampleTag show={inv.is_demo} />
                        </span>
                        <span className="num whitespace-nowrap text-xs text-muted-foreground">{formatDateTime(inv.created_at)}</span>
                        {inv.source === "website" && (
                          <span className="text-xs text-primary">من الموقع{inv.order_number && <> · <bdi className="num">{inv.order_number}</bdi></>}</span>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="w-full max-w-0 truncate">{customer(inv)}</TableCell>
                    <TableCell className="hidden lg:table-cell">{t(paymentLabel(inv))}</TableCell>
                    <TableCell className="hidden xl:table-cell text-xs text-muted-foreground">{inv.created_by_name || "—"}</TableCell>
                    <TableCell><Money value={Number(inv.net_total)} className="font-medium" /></TableCell>
                    <TableCell><SaleStatus sale={inv} /></TableCell>
                    <TableCell onClick={(e) => e.stopPropagation()}>
                      {rowMenu(inv)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TableShell>
        }>
          {byDay(rows).map(([heading, sales]) => (
            <ListRows key={heading} label={t("المبيعات")} heading={heading}>
              {sales.map((inv) => (
                <ListRow key={inv.id} title={inv.customer_name ? <span lang={lang(inv.customer_name)}>{inv.customer_name}</span> : t("عميل نقدي")} onOpen={() => setDetailId(inv.id)}
                         openLabel={`${inv.customer_name ?? t("عميل نقدي")} · ${inv.invoice_number}`}
                         amount={<Money value={Number(inv.net_total)} className={inv.status === "cancelled" ? "font-normal text-muted-foreground line-through" : ""} />}
                         details={[inv.is_demo && <SampleTag show />, <bdi className="num">{inv.invoice_number}</bdi>, formatTime(inv.created_at),
                                   inv.source === "website" ? t("من الموقع") : !USUAL.has(paymentLabel(inv)) && (en && inv.payment_method === "cod" ? "On delivery" : t(paymentLabel(inv)))]}
                         aside={<QuietStatus sale={inv} />} />
              ))}
            </ListRows>
          ))}
        </ResponsiveList>
      </ListState>

      {!list.isLoading && !list.isError && rows.length > 0 && (
        <div className="flex flex-col gap-1">
          <TablePagination page={page} pages={pages} onPage={setPage} pageSize={pageSize}
                           onPageSize={(n) => { setPageSize(n); setPage(1); }} />
          <p className="text-xs text-muted-foreground">
            <Num value={list.data?.total ?? 0} /> مستند {view === "invoices" ? "(فواتير ومرتجعات وملغاة)" : "(عروض أسعار ومسودات)"}
          </p>
        </div>
      )}

      <Sheet open={!!detailId} onOpenChange={(o) => !o && setDetailId(null)}>
        <SheetContent side="left" className="w-full overflow-y-auto sm:max-w-lg">
          <SheetHeader>
            <SheetTitle className="num">
              {d?.status === "returned" ? "مرتجع" : d?.status === "quotation" ? "عرض سعر" : d?.status === "draft" ? "مسودة" : "فاتورة"} {d?.invoice_number ?? ""} <SampleTag show={d?.is_demo} />
            </SheetTitle>
            <SheetDescription>
              {d ? `${d.sale_mode === "wholesale" ? "جملة" : "تجزئة"} · ${dateTime(d.created_at)}` : ""}
            </SheetDescription>
          </SheetHeader>
          {detail.isLoading ? (
            <div className="flex flex-col gap-3 p-4">
              <Skeleton className="h-20 w-full" />
              <Skeleton className="h-40 w-full" />
            </div>
          ) : detail.isError ? (
            <div className="p-4"><ErrorBox message={(detail.error as Error).message} onRetry={() => detail.refetch()} /></div>
          ) : d && dActions && (
            <div className="flex flex-col gap-4 p-4">
              <div className="grid grid-cols-3 gap-2">
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">الإجمالي</p>
                  <p className="num text-sm font-semibold">{moneyEGP(d.net_total ?? d.total)}</p>
                  {discountTotal(d).gt(0) && <p className="num text-[11px] text-muted-foreground">بعد خصم {moneyEGP(discountTotal(d))}{D(d.rounding_amount).gt(0) && ` (منها تقريب ${moneyEGP(d.rounding_amount ?? 0)})`}</p>}
                  {Number(d.tax_amount ?? 0) > 0 && (
                    <p className="num text-[11px] text-muted-foreground">منها ضريبة {moneyEGP(d.tax_amount ?? 0)}</p>
                  )}
                </div>
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">المدفوع</p>
                  <p className="num text-sm font-semibold">{moneyEGP(d.paid_amount ?? 0)}</p>
                  {Number(d.remaining ?? 0) > 0 && <p className="num text-[11px] text-warning-ink">متبقي {moneyEGP(d.remaining ?? 0)}</p>}
                </div>
                <div className="rounded-lg border p-3">
                  <p className="text-xs text-muted-foreground">الحالة</p>
                  <SaleStatus sale={d} />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">
                {d.customer_name ?? "عميل نقدي"} · {paymentLabel(d)}{d.notes ? ` · ${d.notes}` : ""}
              </p>
              {d.sent_by_name && (
                <p className="rounded-lg border p-3 text-xs text-muted-foreground">
                  {tf("البائع {seller}. أُرسلت من جهازه بحساب {sender} بعد إيقاف دخوله.", {
                    seller: `\u2068${d.sold_by_name ?? "—"}\u2069`, sender: `\u2068${d.sent_by_name}\u2069`,
                  })}
                </p>
              )}
              {d.order_number && (
                <p className="rounded-lg border p-3 text-xs text-muted-foreground">
                  فاتورة طلب الموقع <bdi className="font-mono font-semibold text-foreground">{d.order_number}</bdi>. لإلغائها أرجِع الطلب خطوة من «طلبات الموقع».
                </p>
              )}

              <div className="overflow-hidden rounded-xl border">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>الصنف</TableHead>
                      <TableHead>الكمية</TableHead>
                      <TableHead className="text-end">السعر</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(d.items ?? []).map((it, i) => (
                      <TableRow key={i}>
                        <TableCell className="font-medium">{it.product_name}</TableCell>
                        <TableCell className="num">{fq(it.qty)}</TableCell>
                        <TableCell className="num text-end">{moneyEGP(it.unit_price)}</TableCell>
                      </TableRow>
                    ))}
                    {Number(d.delivery_fee ?? 0) > 0 && (
                      <TableRow>
                        <TableCell className="text-muted-foreground" colSpan={2}>التوصيل</TableCell>
                        <TableCell className="num text-end">{moneyEGP(d.delivery_fee ?? 0)}</TableCell>
                      </TableRow>
                    )}
                  </TableBody>
                </Table>
              </div>

              {d.status === "returned" && d.return_of && (
                <div className="flex items-center justify-between gap-2 rounded-xl border p-3 text-sm">
                  <span className="text-muted-foreground">مرتجع من الفاتورة</span>
                  <button type="button" className="num font-mono font-semibold text-primary hover:underline"
                          onClick={() => setDetailId(d.return_of ?? null)}>
                    {d.return_of_number ?? "—"}
                  </button>
                </div>
              )}

              {(d.returns ?? []).length > 0 && (
                <div className="rounded-xl border p-3">
                  <p className="mb-2 flex items-center gap-2 text-sm font-semibold">
                    <Undo2 className="size-4" /> المرتجعات
                    <span className="num ms-auto text-xs font-normal text-muted-foreground">الإجمالي {moneyEGP(d.returns_total ?? 0)}</span>
                  </p>
                  <div className="flex flex-col gap-1.5">
                    {(d.returns ?? []).map((r) => (
                      <button key={r.id} type="button" onClick={() => setDetailId(r.id)}
                              className="flex items-center justify-between gap-2 rounded-md px-1.5 py-1 text-sm hover:bg-muted/60">
                        <span className="num font-mono">{r.invoice_number}</span>
                        <span className="num text-muted-foreground">{moneyEGP(r.net_total)}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="flex flex-wrap gap-2">
                <Button onClick={() => openPrintDoc(`/print/sale/${d.id}`).catch(onFail)}>
                  <Printer data-icon="inline-start" /> طباعة A4
                </Button>
                {hasReceipt(d) && (
                  <Button variant="outline" onClick={() => printReceipt(d.id)}><Receipt className="size-4" /> طباعة إيصال</Button>
                )}
                <Button variant="outline" className="gap-1.5" onClick={() => downloadPdf(d)}>
                  <Download className="size-4" /> PDF
                </Button>
                {dActions.message && (
                  <Button variant="outline" className="gap-1.5" onClick={() => fromSheet(() => setMessageFor(d))}>
                    <MessageCircle className="size-4" /> ابعتها واتساب
                  </Button>
                )}
                {dActions.confirm && (
                  <Button variant="outline" onClick={() => fromSheet(() => setConfirming(d))}>
                    <CheckCheck className="size-4" /> {d.status === "quotation" ? "تحويل لفاتورة" : "تأكيد المسودة"}
                  </Button>
                )}
                {dActions.edit && (
                  <Button variant="outline" onClick={() => fromSheet(() => setEditingId(d.id))}><FilePenLine className="size-4" /> تعديل</Button>
                )}
                {dActions.remove && (
                  <Button variant="destructive" onClick={() => fromSheet(() => setPending({ kind: "delete", sale: d }))}><Trash2 className="size-4" /> حذف</Button>
                )}
                {dActions.returnSale && (
                  <Button variant="outline" disabled={act.isPending} onClick={() => fromSheet(() => setPending({ kind: "full-return", sale: d }))}>
                    {Number(d.returns_total ?? 0) > 0 ? "إرجاع المتبقي" : "مرتجع كامل"}
                  </Button>
                )}
                {dActions.cancel && (
                  <Button variant="destructive" disabled={act.isPending} onClick={() => fromSheet(() => setPending({ kind: "cancel", sale: d }))}>
                    إلغاء الفاتورة
                  </Button>
                )}
              </div>

              {dActions.returnSale && (
                <div className="rounded-xl border p-3">
                  <p className="mb-2 flex items-center gap-2 text-sm font-semibold"><Undo2 className="size-4" /> مرتجع جزئي</p>
                  <div className="flex flex-col gap-2">
                    {(d.items ?? []).map((it, i) => {
                      const left = D(it.qty).minus(it.returned_qty ?? 0);
                      return (
                        <div key={i} className="flex items-center justify-between gap-2 text-sm">
                          <span className="min-w-0 flex-1 truncate">
                            {it.product_name}{" "}
                            <span className="num text-muted-foreground">
                              (مبيع {fq(it.qty)}{Number(it.returned_qty ?? 0) > 0 ? ` · مرتجع ${fq(it.returned_qty)}` : ""})
                            </span>
                          </span>
                          <input
                            className="num w-20 rounded-md border bg-transparent p-1.5 text-center disabled:opacity-50"
                            inputMode="decimal"
                            placeholder="0"
                            disabled={left.lte(0)}
                            value={returnQty[it.product_id] ?? ""}
                            onChange={(e) => setReturnQty((r) => ({ ...r, [it.product_id]: e.target.value }))}
                            aria-label={`كمية مرتجع ${it.product_name} (المتبقي ${fq(left)})`}
                          />
                        </div>
                      );
                    })}
                  </div>
                  <Button variant="outline" className="mt-3 w-full" disabled={act.isPending || !returnTyped.length}
                          onClick={() => fromSheet(() => setPending({ kind: "partial-return", sale: d, items: returnTyped }))}>
                    تنفيذ المرتجع الجزئي
                  </Button>
                </div>
              )}

              {fullyReturned(d) && <p className="text-xs text-muted-foreground">أُرجعت الفاتورة بالكامل.</p>}
            </div>
          )}
        </SheetContent>
      </Sheet>

      <ConfirmDialog
        open={!!pending}
        onClose={() => setPending(null)}
        onConfirm={() => pending && !act.isPending && act.mutate(pending)}
        title={pending ? pendingText[pending.kind].title : ""}
        message={pending ? pendingText[pending.kind].message : ""}
        confirmLabel={pending ? pendingText[pending.kind].label : "تأكيد"}
      />
      <ConfirmDocumentDialog doc={confirming} onClose={() => setConfirming(null)} />
      <EditDocumentModal docId={editingId} onClose={() => setEditingId(null)} />

      <Modal open={!!returned} onClose={() => setReturned(null)} title={`تم تسجيل المرتجع ${returned?.number ?? ""}`}>
        <div className="flex justify-end gap-2 p-1">
          <Button variant="outline" onClick={() => setReturned(null)}>إغلاق</Button>
          <Button onClick={() => { if (returned) printReceipt(returned.id); setReturned(null); }}>
            <Receipt className="size-4" /> طباعة إيصال المرتجع
          </Button>
        </div>
      </Modal>

      <InvoiceMessageDialog sale={messageFor} onClose={() => setMessageFor(null)} onPdf={downloadPdf} />
    </div>
  );
}
