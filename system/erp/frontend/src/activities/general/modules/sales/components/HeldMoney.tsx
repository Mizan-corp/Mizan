// Money taken before there is a bill for it (GET /sales/held): a line over the sales list while any is
// held, so that none is forgotten, and the list of what it was taken for, the oldest first.
import { useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Wallet } from "lucide-react";
import { api } from "@/lib/api";
import { date, moneyEGP } from "@/lib/format";
import { TablePagination } from "@/components/app/shared";
import { Button } from "@/components/kit/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/kit/sheet";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox } from "@/components/ui";
import { moduleDefinition } from "@app/framework/registry";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { unbroken } from "@app/lib/unbroken";
import type { HeldPage, HeldRecord } from "../api";
import { pagesOf } from "../lib";
import "../salesStrings";

function Row({ r }: { r: HeldRecord }) {
  const { t, tf, lang } = useErpText();
  const { tenantTo } = useTenantNav();
  const path = moduleDefinition(r.module)?.recordPath?.(r.record);
  return (
    <li className="flex items-start justify-between gap-4 border-b border-border/50 px-4 py-3 text-sm last:border-0">
      <div className="min-w-0">
        <p className="font-medium text-foreground wrap-anywhere"><bdi lang={lang(r.label)}>{unbroken(r.label)}</bdi></p>
        {(r.name || r.phone) && (
          <p className="text-xs text-muted-foreground wrap-anywhere">
            {r.name && <bdi lang={lang(r.name)}>{r.name}</bdi>}{r.name && r.phone && " · "}{r.phone && <bdi className="num">{r.phone}</bdi>}
          </p>
        )}
        <p className="text-xs text-muted-foreground">
          {tf("من {date}", { date: date(r.since) })}{r.payments > 1 && ` · ${tf("عدد الدفعات: {n}", { n: r.payments })}`}
        </p>
      </div>
      <div className="flex shrink-0 flex-col items-end">
        <span className="num font-semibold">{moneyEGP(r.held)}</span>
        {path && <Link to={tenantTo(path)} aria-label={`${t("افتح")} ${r.label}`} className="py-1 font-semibold text-primary hover:underline max-sm:py-3">{t("افتح")}</Link>}
      </div>
    </li>
  );
}

export function HeldMoney() {
  const { t, tf } = useErpText();
  const [open, setOpen] = useState(false);
  const title = useRef<HTMLHeadingElement>(null);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const list = useQuery({
    queryKey: ["sales", "held", page, pageSize],
    queryFn: () => api.get<HeldPage>("/sales/held", { page, page_size: pageSize }),
    placeholderData: keepPreviousData,
  });
  const held = list.data;
  if (!open && !held?.count) return null;
  return (
    <>
      <div className="flex items-center justify-between gap-3 rounded-xl border bg-card px-4 py-2 text-sm">
        <p className="flex min-w-0 items-center gap-2">
          <Wallet className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          <span>{t("فلوس مدفوعة ولسه ملهاش فاتورة")}: <span className="num whitespace-nowrap font-semibold">{moneyEGP(held?.total ?? 0)}</span></span>
        </p>
        <Button variant="ghost" size="sm" className="shrink-0 font-semibold text-primary max-md:h-11 max-md:px-0" onClick={() => setOpen(true)}>
          {tf("اعرضها ({n})", { n: held?.count ?? 0 })}
        </Button>
      </div>
      <Sheet open={open} onOpenChange={setOpen}>
        {/* Focus starts at the title: the first control is the page size, under a long list. */}
        <SheetContent side="left" initialFocus={title} className="overflow-y-auto data-[side=left]:w-full data-[side=left]:sm:max-w-lg">
          <SheetHeader>
            <SheetTitle ref={title} tabIndex={-1} className="outline-none">{t("فلوس مدفوعة ولسه ملهاش فاتورة")}</SheetTitle>
            <SheetDescription>{t("الأقدم الأول. بتتخصم من الفاتورة لما تتعمل، أو بترجع للعميل.")}</SheetDescription>
          </SheetHeader>
          <div className="flex flex-col gap-3 p-4 pt-0">
            {list.isLoading ? (
              <div className="flex flex-col gap-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-16 w-full" />)}</div>
            ) : list.isError ? (
              <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />
            ) : (
              <>
                <ul role="list" className="rounded-xl border border-border/60 bg-card">
                  {held!.items.map((r) => <Row key={`${r.module} ${r.record}`} r={r} />)}
                </ul>
                {held!.count > pageSize && (
                  <TablePagination page={page} pages={pagesOf(held!.count, pageSize)} onPage={setPage} pageSize={pageSize}
                                   onPageSize={(n) => { setPageSize(n); setPage(1); }} />
                )}
              </>
            )}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
