// A branch's stock movements, newest first: a table, and rows on a phone. On the stock page and under the
// adjustments.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { Empty, ErrorBox } from "@/components/ui";
import { ListRow, ListRows, ResponsiveList } from "@/components/app/list";
import { api } from "@/lib/api";
import { dateTime, qty as fq } from "@/lib/format";
import { sound } from "@/lib/sound";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import { unbroken } from "@app/lib/unbroken";
import type { MovementRow, Paged } from "../api";
import { movementLabel, movementNote } from "../lib";
import "../inventoryStrings";

/** `size`: how many to a page. */
export function MovementsList({ wid, size = 40 }: { wid: string; size?: number }) {
  const { t, tf, named, lang } = useErpText();
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["movements-ledger", wid, page, size],
    queryFn: () =>
      api.get<Paged<MovementRow>>("/stock/movements", {
        warehouse_id: wid,
        page,
        page_size: size,
      }),
    enabled: !!wid,
  });

  const movements = q.data?.items ?? [];

  return q.isLoading ? (
    <div className="flex flex-col gap-2" aria-busy="true" aria-label={t("جارٍ التحميل")}>
      <Skeleton className="h-10 w-full rounded-lg" />
      {Array.from({ length: 8 }).map((_, i) => (
        <Skeleton key={i} className="h-12 w-full rounded-lg" />
      ))}
    </div>
  ) : q.isError ? (
    <ErrorBox message={(q.error as Error).message} onRetry={() => q.refetch()} />
  ) : movements.length === 0 ? (
    <Empty text={t("لا توجد حركات مخزون مسجلة")} hint={t("لم تتم حركات بيع أو شراء أو تحويلات بعد")} />
  ) : (
    <div className="overflow-hidden rounded-xl md:border md:border-border/80 md:bg-card md:shadow-xs">
      <ResponsiveList tableFrom={700} table={<div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
              <TableHead className="p-3 text-start">{t("نوع الحركة")}</TableHead>
              <TableHead className="p-3 text-start">{t("الصنف")}</TableHead>
              <TableHead className="p-3 text-center">{t("الكمية")}</TableHead>
              <TableHead className="p-3 text-start">{t("التاريخ والوقت")}</TableHead>
              <TableHead className="p-3 text-start">{t("الملاحظات")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {movements.map((m) => {
              const meta = movementLabel(m.movement_type);
              return (
                <TableRow
                  key={m.id}
                  className="border-b border-border/40 text-xs hover:bg-muted/30 last:border-0"
                >
                  <TableCell className="p-3">
                    <span
                      className={`inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-semibold ${
                        meta.inbound
                          ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                          : "bg-red-500/10 text-red-700 dark:text-red-400"
                      }`}
                    >
                      {t(meta.label)}
                    </span>
                  </TableCell>
                  <TableCell className="p-3 font-semibold text-foreground">
                    {named(m.product_name ?? "—", m.product_name_en)}
                  </TableCell>
                  <TableCell className="p-3 text-center">
                    <span
                      className={`num font-bold ${
                        meta.inbound
                          ? "text-emerald-600 dark:text-emerald-400"
                          : "text-red-600 dark:text-red-400"
                      }`}
                    >
                      {meta.inbound ? "+" : "−"}
                      {fq(m.qty)}
                    </span>
                  </TableCell>
                  <TableCell className="p-3 text-xs text-muted-foreground">
                    <span className="num">{dateTime(m.created_at)}</span>
                  </TableCell>
                  <TableCell className="p-3 text-xs text-muted-foreground">
                    {movementNote(m, { t, tf }) || "—"}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>}>
        <ListRows label={t("سجل حركات المخزون")}>
          {movements.map((m) => {
            const meta = movementLabel(m.movement_type), name = named(m.product_name ?? "—", m.product_name_en), note = movementNote(m, { t, tf });
            return (
              <ListRow key={m.id} title={<span lang={lang(name)}>{name}</span>} wholeName
                       amount={<span className={cn("num", !meta.inbound && "text-destructive-ink")}>{meta.inbound ? "+" : "−"}{fq(m.qty)}</span>}
                       wholeDetails={3} details={[t(meta.label), <span className="num">{dateTime(m.created_at)}</span>, note && <bdi lang={lang(note)}>{unbroken(note)}</bdi>]} />
            );
          })}
        </ListRows>
      </ResponsiveList>

      {/* Pagination Footer */}
      {q.data && q.data.pages > 1 && (
        <div className="flex items-center justify-between border-t border-border/80 bg-muted/20 px-4 py-2 text-xs max-md:border-0 max-md:bg-transparent max-md:px-0">
          <span className="text-muted-foreground">
            {tf("إجمالي الحركات: {n}", { n: q.data.total })}
          </span>
          <div className="flex items-center gap-1.5">
            <Button
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => {
                sound.click();
                setPage((p) => Math.max(1, p - 1));
              }}
              className="h-7 px-2 text-xs max-md:h-11 max-md:px-4"
            >
              {t("السابق")}
            </Button>
            <span className="num px-2 font-semibold text-foreground">
              {page} / {q.data.pages}
            </span>
            <Button
              variant="outline"
              size="sm"
              disabled={page >= q.data.pages}
              onClick={() => {
                sound.click();
                setPage((p) => p + 1);
              }}
              className="h-7 px-2 text-xs max-md:h-11 max-md:px-4"
            >
              {t("التالي")}
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
