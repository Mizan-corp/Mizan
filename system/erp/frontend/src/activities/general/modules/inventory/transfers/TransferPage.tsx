// One transfer: what was sent and what became of it, who did what, and what this person may do about it.
import { type ReactNode, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { CircleAlert, Printer } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { D } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { printDocument } from "@app/lib/documents";
import { newLocalId } from "@app/lib/offline";
import { unbroken } from "@app/lib/unbroken";
import { Box, Failed, GoTo, Head, PAD, Panel, ROW, Sum, TAP, Waiting } from "../stocktake/parts";
import { type Event, type EventKind, HOME, KEYS, type Line, SEND, takeBack, TOUCHED, type Transfer, useBranches, useTransfer, useWhere } from "./api";
import { Decide } from "./Decide";
import { HowMany } from "./HowMany";
import { InCount, QUIET, Route, Status, useOnce } from "./parts";
import { useWords } from "./words";

const SAID: Record<EventKind, string> = {
  sent: "بعت البضاعة", moved: "نقل البضاعة واستلمها", received: "استلم الكل", part: "استلم جزء، والباقي جاي", short: "استلم، وقال إن ده كل اللي وصل", took_back: "رجّع البضاعة",
  found: "قال إنه وصل", stayed: "رجّعه للمكان اللي طلع منه", lost: "شطبه: ضاع أو اتكسر", sent_more: "زوّده على اللي اتبعت", miscounted: "قال إن الزيادة غلط في العد",
};
const DECISIONS = new Set<EventKind>(["found", "stayed", "lost", "sent_more", "miscounted"]);
const ARRIVED = new Set<EventKind>(["received", "part", "short"]);
const HEAD = "px-3 py-2.5 text-start text-[13px] font-medium text-muted-foreground first:ps-4 last:pe-4 md:first:ps-5 md:last:pe-5";
const CELL = "px-3 py-3 align-top first:ps-4 last:pe-4 md:first:ps-5 md:last:pe-5";
const END = "text-end whitespace-nowrap tabular-nums";

export default function TransferPage() {
  const { id = "" } = useParams();
  const { t } = useWords();
  const q = useTransfer(id), branches = useBranches();
  if (q.isError && !q.data) return <Failed title={t("التحويل ما فتحش")} message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data || !branches.data) return <Waiting boxes={["h-12", "h-40", "h-40"]} />;
  return <One x={q.data} everywhere={branches.data.every((b) => b.mine)} others={!!branches.data.find((b) => b.id === q.data.to_place.id)?.others_receive} here={!!branches.data.find((b) => b.id === q.data.to_place.id)?.mine} />;
}

function One({ x, everywhere, others, here }: { x: Transfer; everywhere: boolean; others: boolean; here: boolean }) {
  const { t, tf, items, name, named, joined, apart, much, money, when, holder, place, lang, en } = useWords();
  const can = useAuth((s) => s.can);
  const [box, setBox] = useState<{ kind: "decide" | "where" | "count"; line: Line } | { kind: "back" } | null>(null);
  const open = x.lines.filter((l) => Number(l.extra) > 0 || (x.ended && Number(l.on_the_way) > 0));
  const close = () => setBox(null);
  const qc = useQueryClient();
  /** Arrived where the product was never counted: recorded, but the branch claims no quantity of it yet. */
  const unknown = (l: Line) => !l.known_there && Number(l.arrived) > 0;
  const counts = here && can("inventory|inventory:approve_count");
  const rest = (l: Line): ReactNode => {
    const some = ([["back", "رجع {n}", ""], ["lost", "اتشطب {n}", "text-destructive-ink"], ["extra", "زيادة {n}", "text-warning-ink"], ["on_the_way", x.ended ? "ناقص {n}" : "في الطريق {n}", "text-warning-ink"]] as const).filter(([k]) => Number(l[k]) > 0);
    return some.map(([k, label, tone], at) => <span key={k} className={tone}>{at > 0 && " · "}{tf(label, { n: much(l[k], l) })}</span>);
  };
  /** What came over what was sent, by the time of this receipt: a decision to send more raises `sent` later. */
  const extra = (e: Event): string[] => (!ARRIVED.has(e.kind) ? [] : x.lines.flatMap((l) => {
    if (!Number(e.quantities[l.id])) return [];
    const sum = (of: Event[]) => of.reduce((all, o) => all.plus(o.quantities[l.id] ?? 0), D(0));
    const over = sum(x.events.slice(0, x.events.indexOf(e) + 1).filter((o) => ARRIVED.has(o.kind))).minus(l.sent).plus(sum(x.events.filter((o) => o.kind === "sent_more")));
    return over.gt(0) ? [`${much(over.toString(), l)} × ${apart(named(l.name, l.name_en))}`] : [];
  }));
  const done = (e: Event): string => {
    const [line, n] = DECISIONS.has(e.kind) ? Object.entries(e.quantities)[0] ?? [] : [];
    const l = x.lines.find((o) => o.id === line);
    const more = extra(e), said = t(SAID[e.kind]);
    return [(more.length ? tf(e.kind === "received" ? "استلم، ووصل زيادة {items}" : "{said}، ووصل زيادة {items}", { said, items: joined(more) }) : said) + (l && n ? `: ${much(n, l)} × ${apart(named(l.name, l.name_en))}` : ""), e.responsible && tf("المسؤول: {who}", { who: apart(e.responsible) }), e.note && apart(e.note)].filter(Boolean).join(en ? ". " : ". ");
  };
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <Head back={HOME} title={x.number} sub={<Route from={x.from_place} to={x.to_place} />} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-5">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          {x.status === "short" && (
            <Panel tone="ask" title={<><CircleAlert className="size-5" aria-hidden />{t(x.may.decide ? "محتاج قرارك" : "مستني قرار الإدارة")}</>}>
              <ul>{open.map((l) => { const extra = Number(l.extra) > 0; return (
                <li key={l.id} className={cn(ROW, "grid gap-3 px-4 py-3 md:flex md:items-center md:px-5")}>
                  <span className="min-w-0 flex-1 [overflow-wrap:anywhere]"><b className="block font-semibold">{unbroken(tf(extra ? "زيادة {n} من {name}" : "ناقص {n} من {name}", { n: much(extra ? l.extra : l.on_the_way, l), name: apart(name(l)) }))}</b>
                    <span className="block text-[13px] text-muted-foreground">{extra ? t("مش محسوبة في رصيد أي فرع لحد ما تقرر.") : [tf("كانت مع {who}", { who: holder(x) }), Number(l.value) > 0 && money(l.value!)].filter(Boolean).join(" · ")}</span></span>
                  {x.may.decide && <Button variant="outline" className={TAP} onClick={() => setBox({ kind: "decide", line: l })}>{t("قرّر")}</Button>}
                </li>); })}</ul>
            </Panel>
          )}
          <Panel title={t("البضاعة")} side={items(x.products)}>
            <table className="w-full text-[15px] md:text-sm">
              <thead><tr className="border-b border-line"><th className={HEAD}>{t("الصنف")}</th><th className={cn(HEAD, "text-end")}>{t("اتبعت")}</th><th className={cn(HEAD, "text-end")}>{t("وصل")}</th><th className={cn(HEAD, "hidden md:table-cell")}>{t("الفرق")}</th></tr></thead>
              <tbody>{x.lines.map((l) => (
                <tr key={l.id} className="border-line [&+&]:border-t">
                  <td className={cn(CELL, "[overflow-wrap:anywhere]")}><button type="button" className="min-h-6 text-start max-md:-my-2.5 max-md:min-h-11 max-md:py-2.5 font-medium underline-offset-4 hover:text-primary hover:underline" lang={lang(name(l))} onClick={() => setBox({ kind: "where", line: l })}>{unbroken(name(l))}</button>
                    {l.batch_number && <small className="block text-[13px] text-muted-foreground">{tf("تشغيلة {n}", { n: apart(l.batch_number) })}</small>}<small className="block text-[13px] md:hidden">{rest(l)}</small>
                    {unknown(l) && <small className="block text-[13px] text-muted-foreground">{t("لسه ما اتجردش")}{counts && <> · <button type="button" className="min-h-6 text-primary underline underline-offset-4 max-md:-my-2.5 max-md:min-h-11" onClick={() => setBox({ kind: "count", line: l })}>{t("اكتب فيه كام")}</button></>}</small>}</td>
                  <td className={cn(CELL, END)}>{much(l.sent, l)}</td><td className={cn(CELL, END)}>{much(D(l.arrived).plus(l.extra).toString(), { unit: "" })}</td><td className={cn(CELL, "hidden md:table-cell")}>{rest(l)}</td>
                </tr>
              ))}</tbody>
            </table>
            {x.lines.some(unknown) && <p className={cn(PAD, "border-t border-line text-[14px] leading-relaxed text-muted-foreground")}>{tf(counts ? "اللي لسه ما اتجردش وصل واتسجل، ورصيده في {place} هيبان لما تكتب فيه كام." : "اللي لسه ما اتجردش وصل واتسجل، ورصيده في {place} هيبان بعد أول جرد.", { place: place(x.to_place) })}</p>}
          </Panel>
          <Panel title={t("مين عمل إيه")}><ol className={cn(PAD, "grid gap-3 text-[14px]")}>{x.events.map((e, at) => (
            <li key={at} className="grid gap-x-4 md:grid-cols-[150px_minmax(0,1fr)]"><span className="text-[13px] text-muted-foreground">{when(e.at)}</span><span className="[overflow-wrap:anywhere]"><b className="font-semibold">{apart(e.by)}</b> {unbroken(done(e))}</span></li>
          ))}</ol></Panel>
        </div>
        <Panel title={t("التفاصيل")} side={<Status of={x.status} />}>
          <dl className="text-[14px]">
            <Sum label={t("من")}>{x.from_place.name}</Sum><Sum label={t("إلى")}>{x.to_place.name}</Sum>
            {x.events[0]?.kind !== "moved" && <Sum label={t("مع")}>{holder(x)}</Sum>}
            {x.request_number && <Sum label={t("طلب")}><bdi dir="ltr">{x.request_number}</bdi></Sum>}
            {Number(x.value) > 0 && <Sum strong label={t("قيمة اللي ما وصلش")}>{money(x.value!)}</Sum>}
          </dl>
          {x.note && <p className={cn(PAD, "border-t border-line text-[14px] whitespace-pre-line [overflow-wrap:anywhere]")}>{x.note}</p>}
          <div className={cn(PAD, "grid gap-2 border-t border-line")}>
            {x.may.receive && <GoTo primary={!(everywhere && others)} to={`${HOME}/${x.id}/receive`}>{t("استلم")}</GoTo>}
            <Button variant="outline" className={TAP} onClick={() => void printDocument(`${HOME}/print/${x.id}`, { lang: en ? "en" : "ar" })}><Printer className="size-[18px]" aria-hidden />{t("اطبع الإذن")}</Button>
            {x.may.take_back && <button type="button" className={QUIET} onClick={() => setBox({ kind: "back" })}>{t(x.status === "partly" ? "رجّع الباقي" : "الغي التحويل")}</button>}
            {(x.status === "received" || x.status === "less") && here && can(SEND) && <GoTo to={`${HOME}/new?back=${x.id}`} className="border-transparent bg-transparent text-primary">{t("رجّعها")}</GoTo>}
          </div>
        </Panel>
      </div>
      {box?.kind === "decide" && <Decide x={x} line={box.line} onClose={close} />}
      {box?.kind === "count" && <HowMany product={{ ...box.line, id: box.line.product_id }} place={x.to_place} hint={t("عِدّ كل اللي في الفرع منه، واللي وصل معاه.")} onClose={close} onSaved={() => { close(); for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] }); }} />}
      {box?.kind === "where" && <WhereIs line={box.line} onClose={close} />}
      {box?.kind === "back" && <TakeBack x={x} onClose={close} />}
    </div>
  );
}

function WhereIs({ line, onClose }: { line: Line; onClose: () => void }) {
  const { t, name, much, place } = useWords();
  const q = useWhere(line.product_id), w = q.data;
  return (
    <Box title={unbroken(name(line))} onClose={onClose}>
      {q.isError ? <p role="alert">{q.error.message}</p> : !w ? <Waiting boxes={["h-32"]} /> : (
        <dl className="-mx-5">
          {w.places.map((p) => <Sum key={p.id} label={place(p)}>{p.qty === null ? <span className="font-normal text-muted-foreground">{t("لسه ما اتجردش")}</span> : much(p.qty, line)}</Sum>)}
          {Number(w.on_the_way) > 0 && <div className={cn(ROW, "flex items-baseline justify-between gap-3 px-4 py-2.5 md:px-5")}><dt>{t("في الطريق")}<small className="block text-[13px] text-muted-foreground">{t("مش بيتباع لحد ما يوصل")}</small></dt><dd className="font-semibold">{much(w.on_the_way, line)}</dd></div>}
          {w.total !== null && <Sum strong label={t(w.places.some((p) => p.qty === null) ? "كل اللي نعرفه عندك" : "كل اللي عندك")}>{much(w.total, line)}</Sum>}
        </dl>
      )}
    </Box>
  );
}

function TakeBack({ x, onClose }: { x: Transfer; onClose: () => void }) {
  const { t, tf, items, name, place, own } = useWords();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [client] = useState(newLocalId);
  const [said, setSaid] = useState<Record<string, boolean>>({});
  const way = x.lines.filter((l) => Number(l.on_the_way) > 0);
  const asks = way.filter((l, at) => l.counted_at_source_at && way.findIndex((o) => o.product_id === l.product_id) === at);
  const part = x.status === "partly";
  const run = useMutation({
    mutationFn: () => takeBack(x.id, { version: x.version, client_id: client, counted: asks.map((l) => ({ line_id: l.id, in_count: said[l.id] })) }),
    onSuccess: () => { for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] }); toast("success", t("البضاعة رجعت للرصيد.")); onClose(); },
    onError: (e: Error) => { toast("error", e.message); void qc.invalidateQueries({ queryKey: KEYS.one(x.id) }); onClose(); },
  });
  const go = useOnce(run);
  return (
    <Box title={t(part ? "ترجّع الباقي؟" : "تلغي التحويل؟")} onClose={onClose} foot={<>
      <Button className={cn(TAP, "flex-1")} disabled={run.isPending || asks.some((l) => said[l.id] === undefined)} onClick={() => go()}>{part ? own.back : t("الغيه")}</Button>
      <button type="button" className={QUIET} onClick={onClose}>{t("لأ، سيبه")}</button></>}>
      <p>{tf("{items} هيرجعوا لرصيد {place}. تأكد إن البضاعة عندك فعلًا.", { items: items(new Set(way.map((l) => l.product_id)).size), place: place(x.from_place) })}</p>
      {asks.map((l) => <div key={l.id} className="mt-3 grid gap-1"><b className="font-semibold">{unbroken(name(l))}</b><InCount at={l.counted_at_source_at!} answer={said[l.id]} onAnswer={(yes) => setSaid((all) => ({ ...all, [l.id]: yes }))} /></div>)}
    </Box>
  );
}
