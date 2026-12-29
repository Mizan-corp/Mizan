// The stock log: every transfer and request for goods, newest first, in the words of the transfers page.
import { useState } from "react";
import { Link } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, Ellipsis, Truck } from "lucide-react";
import { Button } from "@/components/kit/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/kit/dropdown-menu";
import { Skeleton } from "@/components/kit/skeleton";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { BranchNote } from "@app/components/BranchNote";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { useModulesStore } from "@app/stores/modules";
import { Box, Failed, Notice, Panel, ROW, TAP } from "@activities/general/modules/inventory/stocktake/parts";
import { HOME, type Request, REQUESTS, type Status as State, TOUCHED } from "@activities/general/modules/inventory/transfers/api";
import { Asked, QUIET, Route, Status } from "@activities/general/modules/inventory/transfers/parts";
import { Elsewhere, ELSEWHERE, TransfersLine } from "@activities/general/modules/inventory/transfers/ToTransfers";
import { STATUS, useWords } from "@activities/general/modules/inventory/transfers/words";
import "../operationsStrings";

interface Row {
  id: string; doc_number: string; doc_type: "dispatch_order" | "goods_receipt" | "stock_request"; status: string | null; created_by: string | null; created_at: string;
  metadata: { from?: string; to?: string; items?: unknown[]; transfer_id?: string; refused?: boolean };
}
interface Page { items: Row[]; total: number; page: number; pages: number }
const KIND = { dispatch_order: "تحويل", goods_receipt: "استلام من مورد", stock_request: "طلب" };

export default function OperationsPage() {
  const { t } = useWords();
  const can = useAuth((s) => s.can);
  const several = (useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<{ id: string }[]>("/stock/warehouses") }).data?.length ?? 0) > 1;
  const buys = useModulesStore((s) => s.hasModule("purchases")) && can("purchases|finance"); // as its page is guarded
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <h1 className="text-xl font-bold tracking-tight sm:text-2xl">{t("سجل المخزون")}</h1>
      {(several || buys) && <div className={ELSEWHERE}>
        {several && <TransfersLine />}
        {buys && <Elsewhere icon={<Truck aria-hidden />} text={t("بضاعة الموردين بتتسجل من المشتريات.")} to="/purchases" go={t("افتح المشتريات")} />}
      </div>}
      <BranchNote />
      <Log />
    </div>
  );
}

/** The log's lines before they are here. */
const Loading = () => (
  <Panel><ul aria-busy="true">{Array.from({ length: 8 }, (_, i) => (
    <li key={i} className={cn(ROW, "flex min-h-16 items-center justify-between gap-3 px-4 py-2.5 md:px-5")}>
      <span className="grid flex-1 gap-2"><Skeleton className="h-4 w-3/5 max-w-56 bg-muted" /><Skeleton className="h-3 w-4/5 max-w-72 bg-muted" /></span><Skeleton className="h-6 w-16 bg-muted" />
    </li>
  ))}</ul></Panel>
);

function Log() {
  const { t, tf, num } = useWords();
  const can = useAuth((s) => s.can);
  const [page, setPage] = useState(1);
  const [ending, setEnding] = useState<Row | null>(null);
  const q = useQuery({ queryKey: ["operations", "log", page], queryFn: () => api.get<Page>("/operations/", { page, page_size: 50 }), placeholderData: keepPreviousData });
  if (q.isError) return <Failed title={t("سجل المخزون ما فتحش")} message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <Loading />;
  const { items, total, pages } = q.data;
  if (!total) return <Notice icon={<ClipboardList className="size-8" aria-hidden />} title={t("لسه مفيش حاجة في السجل")} text={t("التحويلات وطلبات البضاعة بتظهر هنا.")} />;
  return (
    <>
      <Panel><ul>{items.map((r) => <Line key={r.id} r={r} onEnd={can("operations:cancel") ? setEnding : undefined} />)}</ul></Panel>
      <div className="flex flex-wrap items-center justify-between gap-3 text-[13px] text-muted-foreground">
        <span>{tf("عدد المستندات: {n}", { n: num(total) })}</span>
        {pages > 1 && <div className="flex items-center gap-2">
          <Button variant="outline" className={TAP} disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("السابق")}</Button>
          <span>{tf("صفحة {page} من {pages}", { page: num(page), pages: num(pages) })}</span>
          <Button variant="outline" className={TAP} disabled={page >= pages} onClick={() => setPage(page + 1)}>{t("التالي")}</Button>
        </div>}
      </div>
      {ending && <End r={ending} onClose={() => setEnding(null)} />}
    </>
  );
}

/** A part of a line, with a dot before it except where a line starts: there the dot falls outside and is cut off. */
const PART = "whitespace-nowrap ps-3 before:-ms-2 before:inline-block before:w-2 before:content-['·']";

function Line({ r, onEnd }: { r: Row; onEnd?: (r: Row) => void }) {
  const { t, items, when } = useWords();
  const { tenantTo } = useTenantNav();
  const me = useAuth((s) => s.user?.id);
  const { from, to, items: goods, transfer_id, refused } = r.metadata, ask = r.doc_type === "stock_request";
  const page = ask ? `${REQUESTS}/${r.id}` : transfer_id && `${HOME}/${transfer_id}`;
  // A transfer that all arrived is written «done» on its document.
  const moved = (r.status === "done" ? "received" : r.status) as State;
  const line = <>
    <span className="min-w-0 [overflow-wrap:anywhere]">
      {from && to ? <Route from={{ id: "", name: from }} to={{ id: "", name: to }} /> : <b className="font-semibold">{t(KIND[r.doc_type])}</b>}
      <span className="block overflow-hidden text-[13px] text-muted-foreground"><span className="-ms-3 flex flex-wrap">
        <span className={PART}>{from && to && `${t(KIND[r.doc_type])} `}<bdi dir="ltr" className="tabular-nums">{r.doc_number}</bdi></span>
        {!!goods?.length && <span className={PART}>{items(goods.length)}</span>}
        <span className={cn(PART, "max-md:basis-full")}>{when(r.created_at)}</span>
      </span></span>
    </span>
    {ask ? <Asked of={refused ? "refused" : (r.status ?? "pending") as Request["status"]} mine={r.created_by === String(me)} /> : moved in STATUS && <Status of={moved} />}
  </>;
  const inside = "flex min-h-16 min-w-0 flex-1 items-center justify-between gap-3 px-4 py-2.5 md:px-5";
  return (
    <li className={cn(ROW, "flex items-center")}>
      {page ? <Link to={tenantTo(page)} className={cn(inside, "hover:bg-background")}>{line}</Link> : <div className={inside}>{line}</div>}
      {onEnd && (r.doc_type === "dispatch_order" && r.status === "done" ? (
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" className="me-1 size-11 shrink-0 p-0 md:me-2 md:size-10" aria-label={`${t("أوامر تانية")}: ${r.doc_number}`} />}><Ellipsis className="size-5" aria-hidden /></DropdownMenuTrigger>
          <DropdownMenuContent align="end"><DropdownMenuItem className="min-h-11" onClick={() => onEnd(r)}>{t("الغي التحويل")}</DropdownMenuItem></DropdownMenuContent>
        </DropdownMenu>
      ) : <span className="me-2 w-10 shrink-0 max-md:hidden" />)}
    </li>
  );
}

function End({ r, onClose }: { r: Row; onClose: () => void }) {
  const { t, tf, items, place } = useWords();
  const qc = useQueryClient(), { toast } = useToast();
  const run = useMutation({
    mutationFn: () => api.post(`/operations/${r.id}/cancel`, {}),
    onSuccess: () => { for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] }); toast("success", t("البضاعة رجعت للرصيد.")); onClose(); },
    onError: (e: Error) => { toast("error", e.message); void qc.invalidateQueries({ queryKey: ["operations"] }); onClose(); },
  });
  return (
    <Box title={t("تلغي التحويل؟")} onClose={onClose} foot={<>
      <Button className={cn(TAP, "flex-1")} disabled={run.isPending} onClick={() => run.mutate()}>{t("الغيه")}</Button>
      <button type="button" className={QUIET} onClick={onClose}>{t("لأ، سيبه")}</button></>}>
      <p>{tf("البضاعة ({items}) هترجع من {to} لرصيد {from}. اتأكد إنها رجعت فعلًا.", { items: items(r.metadata.items?.length ?? 0), to: place({ name: r.metadata.to ?? "" }), from: place({ name: r.metadata.from ?? "" }) })}</p>
    </Box>
  );
}
