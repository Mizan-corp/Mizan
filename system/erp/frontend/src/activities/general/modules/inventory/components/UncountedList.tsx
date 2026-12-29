// The inventory page's «لسه ما اتجردش» tab: what this branch hasn't counted yet, the most sold first. Write
// what is on the shelf next to as many as you like and save them together, or say there are none here of the
// ones ticked. Typed numbers and ticks stay while searching and turning pages.
import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { ConfirmDialog, Empty, ErrorBox, Input, useToast } from "@/components/ui";
import { SearchField, TablePagination } from "@/components/app/shared";
import { api } from "@/lib/api";
import { qty as fq } from "@/lib/format";
import { SampleTag } from "@app/components/SampleTag";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { type CountedLine, type Paged, STOCK_KEYS, type UncountedProduct, saveCount } from "../api";
import { TwoReadings } from "@app/components/TwoReadings";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import "../inventoryStrings";

const PAGE = 50;

/** `jump`: each new number brings the list into view, once it is there. */
export function UncountedList({ wid, branch, jump = 0 }: { wid: string; branch: string; jump?: number }) {
  const top = useRef<HTMLDivElement>(null);
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf, en, named, lang } = useErpText();
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [ticked, setTicked] = useState<string[]>([]);
  const [known, setKnown] = useState<Record<string, { name: string; unit: string }>>({});
  const [confirmNone, setConfirmNone] = useState(false);
  const [refused, setRefused] = useState<CountedLine[]>([]);

  const list = useQuery({
    queryKey: ["uncounted", wid, search, page],
    queryFn: () => api.get<Paged<UncountedProduct>>("/inventory/stock/uncounted", { warehouse_id: wid, search: search || undefined, page, page_size: PAGE }),
    placeholderData: keepPreviousData,
  });
  const loaded = !!list.data;
  useEffect(() => { if (jump && loaded) top.current?.scrollIntoView({ block: "start" }); }, [jump, loaded]);
  const rows = list.data?.items ?? [];
  const written = Object.entries(typed).filter(([, v]) => v.trim());
  const wrong = written.filter(([id, v]) => readQuantity(v, known[id]?.unit) === null);

  const save = useMutation({
    mutationFn: (none: boolean) => saveCount({
      warehouse_id: wid, first_only: true,
      items: none ? ticked.map((product_id) => ({ product_id, qty: "0" }))
        : written.map(([product_id, v]) => ({ product_id, qty: readQuantity(v, known[product_id]?.unit)!.toString() })),
    }),
    onSuccess: ({ items }) => {
      const done = new Set(items.filter((i) => i.status !== "needs_approval").map((i) => i.product_id));
      const saved = items.filter((i) => i.status === "saved").length;
      const late = items.filter((i) => i.status === "already_counted").length;
      if (saved) toast("success", tf("اتجرد في «{branch}»: {n}", { branch, n: saved }));
      if (late) toast("info", tf("حد غيرك جردهم قبلك، ورصيدهم فضل زي ما هو: {n}", { n: late }));
      setRefused(items.filter((i) => i.status === "needs_approval"));
      setTyped((now) => Object.fromEntries(Object.entries(now).filter(([id]) => !done.has(id))));
      setTicked((now) => now.filter((id) => !done.has(id)));
      setConfirmNone(false);
      setPage(1);
      for (const k of STOCK_KEYS) qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e) => { setConfirmNone(false); toast("error", (e as Error).message); },
  });
  const remember = (r: UncountedProduct) => setKnown((now) => ({ ...now, [r.product_id]: { name: named(r.name, r.name_en), unit: r.unit } }));

  if (list.isLoading) {
    return (
      <div className="flex flex-col gap-2" aria-busy="true">
        {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-12 w-full rounded-lg" />)}
      </div>
    );
  }
  if (list.isError) return <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />;

  const allTicked = rows.length > 0 && rows.every((r) => ticked.includes(r.product_id));
  return (
    <div ref={top} className="flex scroll-mt-20 flex-col gap-4">
      <p className="m-0 text-xs text-muted-foreground">
        {t("الأصناف دي بتتباع عادي، بس محدش يعرف باقي منها كام. عدّ الموجود واكتبه: من بعدها الرصيد بيتحسب لوحده.")}
      </p>
      {refused.length > 0 && (
        <div role="alert" className="rounded-xl border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-200">
          <p className="m-0 font-bold">{t("دول محتاجين اعتماد المدير عشان أقل من المسجل، ولسه ما اتحفظوش:")}</p>
          <ul className="m-0 mt-1 list-inside list-disc ps-0">
            {refused.map((r) => (
              <li key={r.product_id}>{tf("{name}: كتبت {counted}", { name: known[r.product_id]?.name ?? "", counted: fq(r.counted) })}</li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <div className="min-w-56 flex-1">
          <SearchField value={search} onChange={(v) => { setSearch(v); setPage(1); }} placeholder={t("ابحث بالاسم أو الكود أو الباركود…")} />
        </div>
        <Button variant="outline" disabled={!ticked.length || save.isPending} onClick={() => setConfirmNone(true)}>
          {ticked.length ? tf("مفيش منهم هنا ({n})", { n: ticked.length }) : t("مفيش منهم هنا")}
        </Button>
        <Button disabled={wrong.length > 0 || save.isPending}
                onClick={() => (written.length ? save.mutate(false) : toast("error", t("اكتب العدد الموجود قدام صنف واحد على الأقل")))}>
          {written.length ? tf("احفظ الجرد ({n})", { n: written.length }) : t("احفظ الجرد")}
        </Button>
      </div>

      {!rows.length ? (
        search
          ? <Empty text={t("لا توجد نتائج")} />
          : <Empty text={t("كل أصناف الفرع معدودة")} hint={t("أي صنف جديد من غير كمية هيظهر هنا.")} />
      ) : (
        <div className="overflow-hidden rounded-xl border border-border/80 bg-card shadow-xs">
          <Table>
            <TableHeader>
              <TableRow className="border-b border-border/80 bg-muted/40 text-[11px] font-semibold text-muted-foreground">
                <TableHead className="w-10 p-3 text-center">
                  <input type="checkbox" aria-label={t("تحديد كل أصناف الصفحة")} checked={allTicked}
                         onChange={(e) => {
                           rows.forEach(remember);
                           const here = rows.map((r) => r.product_id);
                           setTicked(e.target.checked ? Array.from(new Set([...ticked, ...here])) : ticked.filter((id) => !here.includes(id)));
                         }}
                         className="size-4 cursor-pointer rounded max-md:size-6 border-border accent-primary" />
                </TableHead>
                <TableHead className="p-3 text-start">{t("الصنف")}</TableHead>
                <TableHead className="hidden p-3 text-center sm:table-cell">{t("اتباع منه")}</TableHead>
                <TableHead className="w-32 p-3 text-start">{t("الموجود")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((r) => {
                const name = named(r.name, r.name_en);
                const value = typed[r.product_id] ?? "";
                return (
                  <TableRow key={r.product_id} className="border-b border-border/40 text-xs last:border-0 hover:bg-muted/30">
                    <TableCell className="w-10 p-3 text-center">
                      <input type="checkbox" aria-label={tf("تحديد {name}", { name })} checked={ticked.includes(r.product_id)}
                             onChange={(e) => { remember(r); setTicked(e.target.checked ? [...ticked, r.product_id] : ticked.filter((id) => id !== r.product_id)); }}
                             className="size-4 cursor-pointer rounded max-md:size-6 border-border accent-primary" />
                    </TableCell>
                    <TableCell className="w-full max-w-0 whitespace-normal p-3">
                      <span className="line-clamp-2 break-words font-semibold text-foreground" lang={lang(name)}>{name}</span>
                      <span className="mt-0.5 flex flex-wrap gap-x-2 text-[10px] text-muted-foreground">
                        <SampleTag show={r.is_demo} />
                        {(r.code || r.barcode) && <span className="num" dir="ltr">{r.code || r.barcode}</span>}
                        {(r.code || r.barcode) && Number(r.sold) > 0 && <span className="sm:hidden" aria-hidden>·</span>}
                        {Number(r.sold) > 0 && <span className="sm:hidden">{tf("اتباع {n}", { n: fq(r.sold) })}</span>}
                      </span>
                    </TableCell>
                    <TableCell className="num hidden p-3 text-center text-muted-foreground sm:table-cell">{Number(r.sold) > 0 ? fq(r.sold) : "—"}</TableCell>
                    <TableCell className="p-3">
                      <span className="flex items-center gap-1.5">
                        <Input className="num h-9 w-20 max-md:h-11" inputMode="decimal" value={value} aria-label={tf("الموجود من {name}", { name })}
                               aria-invalid={(!!value.trim() && readQuantity(value, r.unit) === null) || undefined}
                               onChange={(e) => { remember(r); setTyped({ ...typed, [r.product_id]: e.target.value }); }} />
                        <span className="text-[10px] text-muted-foreground" lang={lang(unitName(r.unit, en))}>{unitName(r.unit, en)}</span>
                      </span>
                      {readsTwoWays(value, r.unit) && (
                        <TwoReadings typed={value} unit={r.unit} className="mt-1.5 max-w-36" onPick={(qty) => setTyped({ ...typed, [r.product_id]: qty })} />
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
      <TablePagination page={page} pages={list.data?.pages ?? 1} onPage={setPage} pageSize={PAGE} onPageSize={() => setPage(1)} />

      <ConfirmDialog open={confirmNone} onClose={() => setConfirmNone(false)} onConfirm={() => save.mutate(true)} danger={false}
                     title={tf("مفيش منهم في «{branch}»؟", { branch })}
                     message={tf("عدد الأصناف: {n}. رصيدهم في الفرع ده هيبقى صفر، ومش هيتباعوا منه لحد ما يجيلهم بضاعة أو تجردهم.", { n: ticked.length })}
                     confirmLabel={t("أيوه، مفيش")} />
    </div>
  );
}
