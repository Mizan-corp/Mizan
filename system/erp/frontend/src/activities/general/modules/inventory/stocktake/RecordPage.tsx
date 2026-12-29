// An approved stocktake: what he has now, what changed, who counted and who approved, and what is next.
import { Check, Printer } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { openPrintDoc } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { plainError } from "@app/lib/plainError";
import { type Review, type Stocktake, useOverview } from "./api";
import { Changes, Haves } from "./lists";
import { GoTo, Head, Meter, Num, PAD, Panel, ROW, SignedMoney, Sum, TAP } from "./parts";
import { FinishThese, HOME, smallest, startUrl } from "./StocktakesPage";
import { num, useWords } from "./words";

/** Counts that came once it was closed: kept, named, and changing nothing by themselves. */
export function LateCounts({ r }: { r: Review }) {
  const { t, tf, items, name, names, unit, lang } = useWords();
  if (!r.late_lines.length) return null;
  const who = (u: string) => r.people.find((p) => p.user_id === u)?.full_name ?? "";
  return (
    <Panel tone="ask" title={t("وصل بعد ما الجرد اتقفل")} side={items(r.late_lines.length)}>
      <p className={cn(PAD, "text-[14px] text-muted-foreground")}>{t("محفوظ هنا وما غيّرش الرصيد. لو الكمية موجودة فعلاً، اجرد الصنف تاني.")}</p>
      <ul className="border-t border-line">{r.late_lines.map((l) => (
        <li key={l.product_id} className={cn(ROW, "flex min-h-14 items-center gap-3 px-4 py-2 md:px-5")}>
          <span className="min-w-0 flex-1"><b className="block font-semibold [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</b>
            <small className="block text-[13px] text-muted-foreground">{[l.approved === null ? t("ما كانش معدود") : tf("كان معدود {n}", { n: num(l.approved) }), names(Object.entries(l.by_person).map(([u, q]) => tf("{who} عدّ {n}", { who: who(u), n: num(q) })))].filter(Boolean).join(" · ")}</small></span>
          <span className="shrink-0 text-end"><b className="text-lg font-bold"><Num>{l.counted}</Num></b><small className="block text-[12px] text-muted-foreground">{unit(l) || t("باللي وصل")}</small></span>
        </li>))}</ul>
    </Panel>
  );
}

export function Record({ s, r, just }: { s: Stocktake; r: Review; just: boolean }) {
  const { t, tf, items, title, name, names, named, shelf, money, worth, en, lang, phone, when } = useWords();
  const { toast } = useToast();
  const overview = useOverview(just ? s.warehouse_id : null).data;
  const first = r.lines.filter((l) => l.status === "first"), changed = r.lines.filter((l) => !l.first && (l.status === "difference" || l.status === "none_left"));
  const skipped = r.lines.filter((l) => l.status === "skipped"), posted = r.lines.length - skipped.length;
  const net = Number(r.totals.short.value) + Number(r.totals.over.value);
  const fresh = first.length === posted;
  const next = overview && !overview.open ? smallest(overview) : undefined;
  const nextName = next && (next.category_id ? named(next.name ?? "", next.name_en) : shelf(next.shelf_number));
  const print = () => openPrintDoc(`${HOME}/print/${s.id}`, { lang: en ? "en" : "ar" }).catch((e: Error) => toast("error", plainError(e)));
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <Head back={HOME} title={tf("جرد رقم {n}", { n: s.number })} sub={`${title(s)} · ${s.warehouse_name}`} />
      {just && (
        <section role="status" className="flex items-center gap-4 py-2">
          <span className="grid size-12 shrink-0 place-items-center rounded-full bg-success text-success-foreground"><Check className="size-6" aria-hidden /></span>
          <div><h2 className="text-lg font-semibold">{t(fresh ? "بقى عندك رصيد" : "الجرد اتعتمد")}</h2>
            <p className="text-[15px] text-muted-foreground md:text-sm">{fresh ? tf(Number(r.totals.first.value) ? "{items}، القيمة {value}." : "{items}. القيمة لما تكتب التكلفة.", { items: items(first.length), value: money(r.totals.first.value) }) : tf("رصيد {items} اتظبط على اللي عدّيتوه، ناقص اللي اتباع بعد العد.", { items: items(posted) })}</p></div>
        </section>
      )}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-5">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <LateCounts r={r} />
          {first.length > 0 && <Panel title={t(fresh ? "اللي عندك" : "اتعدّوا لأول مرة")} side={items(first.length)}><Haves lines={first} /></Panel>}
          {!fresh && <Panel title={t(changed.length ? "اللي اتغيّر" : "مفيش فرق")} side={changed.length > 0 && <SignedMoney value={net} />}>
            {changed.length ? <Changes lines={changed} /> : <p className={cn(PAD, "text-[15px] text-muted-foreground")}>{t("كل اللي اتجرد قبل كده طلع مطابق.")}</p>}</Panel>}
          {skipped.length > 0 && <Panel title={t("اتسابوا زي ما هم")} side={items(skipped.length)}><ul>{skipped.map((l) => <li key={l.product_id} className={cn(ROW, "px-4 py-3 md:px-5")} lang={lang(name(l))}>{name(l)}</li>)}</ul></Panel>}
        </div>
        <aside className="grid gap-4">
          <Panel title={t("التفاصيل")}>
            <dl className="text-[14px]">
              <Sum label={t("اللي اتجرد")}>{title(s)}</Sum>
              {s.counted_by.length > 0 && <Sum label={t("عدّه")}>{names(s.counted_by)}</Sum>}
              <Sum label={t("اتعتمد")}>{s.closed_by_name}<small className="block text-[13px] font-normal text-muted-foreground">{dateTime(s.closed_at)}</small></Sum>
              {!fresh && <Sum label={t("مطابق")}>{items(r.totals.same)}</Sum>}
              {first.length > 0 && <Sum label={t("رصيد أول المدة")} n={first.length}>{worth(r.totals.first.value)}</Sum>}
              {r.not_counted > 0 && <Sum label={t("ما اتعدّش")}>{items(r.not_counted)}</Sum>}
              {!r.phones_known && <Sum label={t("أجهزة ما خلّصتش")}>{t("مش معروف")}</Sum>}
              {r.phones.length > 0 && <Sum label={t("اتعتمد من غير اللي على")}>{r.phones.map((p) => <span key={p.user_id + p.device_id} className="block">{tf("{who} ({phone})", { who: names([p.full_name]), phone: phone(p.kind) })}<small className="block text-[13px] font-normal text-muted-foreground">{tf("آخر اتصال {when}", { when: when(p.last_seen_at) })}</small></span>)}</Sum>}
            </dl>
            <div className={cn(PAD, "border-t border-line")}><Button variant="outline" className={TAP} onClick={print}><Printer className="size-[18px]" aria-hidden />{t("اطبع المحضر")}</Button></div>
          </Panel>
          {!!overview?.unfinished && <FinishThese n={overview.unfinished} primary={!next} />}
          {next && overview && (
            <Panel title={t("كمّل الباقي")}><div className={cn(PAD, "grid gap-3 text-[15px] md:text-sm")}>
              <p>{tf("اتجرد {n} من {of} صنف في المحل.", { n: num(overview.counted), of: num(overview.products) })}</p><Meter n={overview.counted} of={overview.products} />
              <div className="flex flex-wrap gap-2"><GoTo primary to={startUrl({ category_id: next.category_id, shelf_number: next.shelf_number })}>{tf(next.counted ? "كمّل {what}" : "اجرد {what}", { what: nextName ?? "" })}</GoTo><GoTo to={HOME} className="border-transparent bg-transparent">{t("مش دلوقتي")}</GoTo></div>
            </div></Panel>
          )}
        </aside>
      </div>
    </div>
  );
}
