// The medicines in stock with no expiry date (a count finds them so): what is on the box is written here, for all of them or
// for one batch at a time. Made for a scanner: scan a box, type its batch and date, Enter, and scan the next.
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CalendarPlus, Search } from "lucide-react";
import { Badge, Button, Empty, ErrorBox, Input, Spinner, useToast } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { D, readAmount } from "@/lib/format";
import { ExpiredNote, hasExpired } from "@app/components/ExpiredNote";
import { SampleTag } from "@app/components/SampleTag";
import { useIsSample } from "@app/lib/samples";
import { quantity } from "@app/lib/unitWords";
import { type UndatedLot, useUndated, writeDate } from "../api";
import { useAmounts } from "../strings";

const LABEL = "mb-1 block text-[13px] font-semibold text-muted-foreground", FIELD = "h-11", WRONG = "mt-1 block text-[13px] font-medium text-destructive-ink";

function DateForm({ lot, onDone, onCancel }: { lot: UndatedLot; onDone: (left: string) => void; onCancel: () => void }) {
  const { t, tf, en } = useAmounts();
  const { toast } = useToast();
  const client = useQueryClient();
  const [f, setF] = useState({ batch: lot.batch_number ?? "", expiry: "", qty: "" });
  const [tried, setTried] = useState(false);
  const all = D(lot.qty), typed = f.qty.trim() ? readAmount(f.qty, 3) : all;
  const wrong = {
    batch: f.batch.trim() ? "" : t("اكتب رقم التشغيلة"),
    expiry: f.expiry ? "" : t("اكتب تاريخ الصلاحية"),
    qty: typed && typed.gt(0) && typed.lte(all) ? "" : tf(all.isInteger() ? "اكتب عدد من 1 لـ {n}" : "اكتب عدد أكبر من صفر، ومش أكتر من {n}", { n: all.toString() }),
  };
  const save = useMutation({
    mutationFn: () => writeDate(lot, { batch_number: f.batch.trim(), expiry_date: f.expiry, qty: typed!.toString() }),
    onSuccess: async (r) => {
      const left = D(r.left), batch = `\u2068${r.batch_number}\u2069`;
      toast("success", left.gt(0) ? tf("اتسجّلت التشغيلة {batch}. فاضل {n} من غير تاريخ.", { batch, n: quantity(left, lot.unit, en) }) : tf("اتسجّلت التشغيلة {batch}.", { batch }));
      await Promise.all([client.invalidateQueries({ queryKey: ["batches"] }), client.invalidateQueries({ queryKey: ["pharmacy"] })]);
      setF({ batch: "", expiry: "", qty: "" });
      setTried(false);
      onDone(r.left);
    },
    onError: () => client.invalidateQueries({ queryKey: ["batches", "undated"] }), // the quantity may have changed
  });
  const id = (what: string) => `undated-${what}-${lot.id}`;
  const said = (what: keyof typeof wrong) => tried && wrong[what] && <span id={id(`${what}-wrong`)} className={WRONG}>{wrong[what]}</span>;
  const field = (what: keyof typeof wrong) => ({ id: id(what), className: FIELD, "aria-invalid": (tried && !!wrong[what]) || undefined, "aria-describedby": tried && wrong[what] ? id(`${what}-wrong`) : undefined });

  return (
    <form noValidate className="grid items-start gap-3 border-t border-line bg-secondary/20 p-3 sm:grid-cols-2 lg:grid-cols-[1fr_1fr_1fr_auto]"
      onSubmit={(e) => { e.preventDefault(); setTried(true); if (!save.isPending && !wrong.batch && !wrong.expiry && !wrong.qty) save.mutate(); }}>
      <div>
        <label htmlFor={id("batch")} className={LABEL}>{t("رقم التشغيلة")}</label>
        <Input {...field("batch")} autoFocus dir="ltr" maxLength={64} autoComplete="off" value={f.batch} onChange={(e) => setF({ ...f, batch: e.target.value })} />
        {said("batch")}
      </div>
      <div>
        <label htmlFor={id("expiry")} className={LABEL}>{t("تاريخ الصلاحية")}</label>
        <Input {...field("expiry")} type="date" value={f.expiry} onChange={(e) => setF({ ...f, expiry: e.target.value })}
          {...(hasExpired(f.expiry) && { "aria-describedby": id("expired") })} />
        {said("expiry")}<ExpiredNote id={id("expired")} expiry={f.expiry} />
      </div>
      <div>
        <label htmlFor={id("qty")} className={LABEL}>{t("الكمية من التشغيلة دي")}</label>
        <Input {...field("qty")} inputMode="decimal" className={`${FIELD} num`} placeholder={all.toString()} value={f.qty} onChange={(e) => setF({ ...f, qty: e.target.value })} />
        {said("qty") || (all.gt(1) && <span className="mt-1 block text-[13px] text-muted-foreground">{tf("من {n}. لو فيه تشغيلات تانية، اكتب عدد دي بس.", { n: quantity(all, lot.unit, en) })}</span>)}
      </div>
      <div className="flex gap-2 lg:pt-6">
        <Button type="submit" className="h-11 flex-1 font-bold" disabled={save.isPending}>{save.isPending ? <Spinner /> : t("احفظ")}</Button>
        <Button type="button" variant="ghost" className="h-11" onClick={onCancel}>{t("الغي")}</Button>
      </div>
      {save.isError && <div className="sm:col-span-2 lg:col-span-4"><ErrorBox message={(save.error as Error).message} /></div>}
    </form>
  );
}

/** `branch`: one branch's list, as the stocktake's page leads to it; `onAll` opens every branch's. */
export function UndatedList({ mayWrite, branch, onAll }: { mayWrite: boolean; branch?: string | null; onAll?: () => void }) {
  const { t, tf, en, named, items, pieces } = useAmounts();
  const isSample = useIsSample("batches_lots");
  const [typed, setTyped] = useState(""), [search, setSearch] = useState(""), [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const box = useRef<HTMLInputElement>(null);
  const list = useUndated({ warehouseId: branch, search, page }), r = list.data;

  useEffect(() => {
    const at = setTimeout(() => { setSearch(typed.trim()); setPage(1); }, 300);
    return () => clearTimeout(at);
  }, [typed]);
  // One medicine found, as a scanned box does: its form opens by itself.
  const only = search && !list.isPlaceholderData && r?.found === 1 ? r.items[0]!.id : null;
  useEffect(() => { if (only && mayWrite) setOpen(only); }, [only, mayWrite]);
  const next = () => { setOpen(null); setTyped(""); setSearch(""); box.current?.focus(); };

  if (list.isError) return <ErrorBox message={(list.error as Error).message} onRetry={() => list.refetch()} />;
  if (!r) return <div className="flex flex-col gap-2" aria-busy="true">{Array.from({ length: 5 }, (_, i) => <Skeleton key={i} className="h-14 w-full" />)}</div>;
  const all = branch && onAll && <Button variant="outline" className="h-11 shrink-0" onClick={() => { setPage(1); onAll(); }}>{t("كل الفروع")}</Button>;
  if (!r.total) return <div className="flex flex-col items-center gap-3"><Empty text={t("كل اللي في المخزن ليه تاريخ صلاحية")} />{all}</div>;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-semibold">{tf(branch ? "{items} ({pieces}) في الفرع من غير تاريخ صلاحية" : "{items} ({pieces}) من غير تاريخ صلاحية", { items: items(r.total), pieces: pieces(r.pieces) })}</h2>
        {all}
      </div>
      <p className="text-sm text-muted-foreground">{t("بيتباعوا عادي بعد اللي ليه تاريخ، والكاشير بيتقال له يبص على العلبة. المراقب مش بيتصرف قبل ما تكتبهم.")}</p>
      <form className="relative max-w-md" role="search" onSubmit={(e) => { e.preventDefault(); setSearch(typed.trim()); setPage(1); }}>
        <Search className="pointer-events-none absolute start-3 top-1/2 size-4.5 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <Input ref={box} type="search" className="h-11 ps-10" aria-label={t("امسح العلبة أو ابحث بالاسم")} placeholder={t("امسح العلبة أو ابحث بالاسم")} value={typed} onChange={(e) => setTyped(e.target.value)} />
      </form>
      {!r.items.length ? <Empty text={t("مفيش حاجة من غير تاريخ بالاسم ده")} /> : (
        <ul className="divide-y divide-line overflow-hidden rounded-xl border border-line bg-card">
          {r.items.map((l) => {
            const name = named(l.product_name, l.product_name_en);
            return (
              <li key={l.id}>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
                  <div className="min-w-0 flex-1 basis-48">
                    <p className="font-semibold [overflow-wrap:anywhere]"><bdi>{name}</bdi> <SampleTag show={isSample(l.id)} /></p>
                    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted-foreground">
                      <span>{l.warehouse_name}</span>
                      {l.batch_number && <span>{t("رقم التشغيلة")} <bdi className="num" dir="ltr">{l.batch_number}</bdi></span>}
                      {l.is_controlled && <span className="font-medium text-destructive-ink">{t("مراقب: مش بيتصرف قبل ما تكتبهم")}</span>}
                      {l.status !== "active" && <Badge tone="warning">{t("محجوز")}</Badge>}
                    </p>
                  </div>
                  <b className="num shrink-0 text-base">{quantity(D(l.qty), l.unit, en)}</b>
                  {mayWrite && open !== l.id && <Button variant="outline" className="h-11 shrink-0 max-sm:w-full" onClick={() => setOpen(l.id)} aria-label={`${t("اكتب التاريخ")}: ${name}`}><CalendarPlus size={16} aria-hidden /> {t("اكتب التاريخ")}</Button>}
                </div>
                {open === l.id && <DateForm key={l.id} lot={l} onCancel={() => setOpen(null)} onDone={(left) => { if (!D(left).gt(0)) next(); }} />}
              </li>
            );
          })}
        </ul>
      )}
      {r.pages > 1 && (
        <nav className="flex items-center justify-between gap-3 text-sm text-muted-foreground">
          <Button variant="outline" className="h-11" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t("اللي فات")}</Button>
          <span>{tf("صفحة {n} من {of}", { n: r.page, of: r.pages })}</span>
          <Button variant="outline" className="h-11" disabled={page >= r.pages} onClick={() => setPage(page + 1)}>{t("اللي بعده")}</Button>
        </nav>
      )}
    </div>
  );
}
