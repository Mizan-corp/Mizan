// One request for goods. Who answers it approves each quantity, or less, or refuses with a reason; whoever asked
// sees what was asked beside what was approved, or why not.
import { type ReactNode, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { Minus, Plus } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { D, latinDigits } from "@/lib/format";
import { cn } from "@/lib/utils";
import { TwoReadings } from "@app/components/TwoReadings";
import { readQuantity, readsTwoWays, stepped, unread } from "@app/lib/quantity";
import { unbroken } from "@app/lib/unbroken";
import { Box, Failed, FOOT, GoTo, Head, PAD, PAGE, Panel, ROW, Sum, TAP, Waiting } from "../stocktake/parts";
import { approve, type AskedLine, endRequest, HOME, type Request, useRequest } from "./api";
import { Asked, HALF, halved, QTY, QUIET, Route, STEP, useOnce } from "./parts";
import { useWords } from "./words";

export default function RequestPage() {
  const { id = "" } = useParams();
  const { t } = useWords();
  const q = useRequest(id);
  if (q.isError && !q.data) return <Failed title={t("الطلب ما فتحش")} message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <Waiting boxes={["h-12", "h-48", "h-32"]} />;
  return q.data.may.answer ? <Answer x={q.data} /> : <One x={q.data} />;
}

/** What any change to a request does after it. */
function useDone() {
  const qc = useQueryClient();
  const { toast } = useToast();
  return { ok: (text: string) => { void qc.invalidateQueries({ queryKey: ["operations"] }); toast("success", text); }, no: (e: Error) => { void qc.invalidateQueries({ queryKey: ["operations"] }); toast("error", e.message); } };
}

function Answer({ x }: { x: Request }) {
  const { t, tf, own, name, place, apart, much, when, lang } = useWords();
  const done = useDone();
  const [yes, setYes] = useState<Record<string, string>>(() => Object.fromEntries(x.lines.map((l) => [l.product_id, String(Number(l.asked))])));
  const [refusing, setRefusing] = useState(false);
  const n = (l: AskedLine) => readQuantity(yes[l.product_id], l.unit);
  const bad = x.lines.some((l) => { const v = n(l); return !v || v.lt(0) || v.gt(l.asked) || halved(v, l.unit, l.asked); }), none = x.lines.every((l) => !n(l)?.gt(0));
  const run = useMutation({ mutationFn: () => approve(x.id, x.lines.map((l) => ({ product_id: l.product_id, qty: n(l)!.toString() }))), onSuccess: () => done.ok(t("وافقت على الطلب.")), onError: done.no });
  const go = useOnce(run);
  const who = apart(x.asked_by.split(" ")[0]);
  return (
    <div className={cn(PAGE, "md:max-w-2xl")}>
      <Head back={HOME} title={tf("طلب {place}", { place: place(x.to_place) })} sub={<>{tf("من {place}", { place: place(x.from_place) })} · <bdi dir="ltr">{x.number}</bdi></>} />
      <p className="text-[15px] leading-relaxed text-muted-foreground [overflow-wrap:anywhere] md:text-sm">{tf("{who} طلبها، {when}", { who, when: when(x.asked_at) })}{x.note && <>: {apart(x.note)}</>}</p>
      <Panel><ul>{x.lines.map((l) => {
        const v = n(l), less = v && v.lt(l.asked) ? D(l.asked).minus(v) : null;
        const set = (qty: string) => setYes((all) => ({ ...all, [l.product_id]: qty }));
        const step = (by: number) => { const qty = stepped(yes[l.product_id], l.unit, by); set(D(qty).gt(l.asked) ? D(l.asked).toString() : qty); };
        return (
          <li key={l.product_id} className={cn(ROW, "grid gap-1 px-4 py-3 md:px-5", less && "bg-warning/10")}>
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1"><b className="block font-semibold leading-snug [overflow-wrap:anywhere]" lang={lang(name(l))}>{unbroken(name(l))}</b>
                <small className="block text-[13px] text-muted-foreground">{tf("طلب {n}", { n: much(l.asked, l) })} · {l.available === null ? t("لسه ما اتجردش هنا") : tf("المتاح {n}", { n: much(l.available, l) })}</small></span>
              <button type="button" className={STEP} aria-label={`${t("أقل")}: ${name(l)}`} disabled={!v?.gt(0)} onClick={() => step(-1)}><Minus className="size-[18px]" aria-hidden /></button>
              <Input className={cn(QTY, "w-16 bg-card md:w-20")} dir="ltr" inputMode="decimal" autoComplete="off" value={yes[l.product_id]} aria-invalid={!v || v.gt(l.asked) || undefined} aria-label={tf("هيتبعت من {name}", { name: name(l) })} onChange={(e) => set(latinDigits(e.target.value))} />
              <button type="button" className={STEP} aria-label={`${t("أكتر")}: ${name(l)}`} disabled={unread(yes[l.product_id], l.unit) || !!v?.gte(l.asked)} onClick={() => step(1)}><Plus className="size-[18px]" aria-hidden /></button>
            </div>
            {readsTwoWays(yes[l.product_id], l.unit) && <TwoReadings typed={yes[l.product_id]} unit={l.unit} onPick={set} />}
            {halved(v, l.unit, l.asked) && <p className="text-[14px] text-destructive-ink">{unbroken(tf(HALF, { name: apart(name(l)) }))}</p>}
            {less && <p className="text-[14px] text-warning-ink">{tf("أقل من المطلوب بـ{n}", { n: much(less.toString(), l) })}</p>}
          </li>
        );
      })}</ul></Panel>
      <div className={cn(FOOT, "flex-wrap items-center md:justify-end")}>
        {!x.mine && <p className="basis-full text-[14px] leading-relaxed text-muted-foreground md:flex-1 md:basis-0">{tf("{who} هيشوف الكميات اللي وافقت عليها.", { who })}</p>}
        <Button className={cn(TAP, "flex-1 md:min-w-36 md:flex-none")} disabled={bad || none || run.isPending} onClick={() => go()}>{own.yes}</Button>
        <Button variant="outline" className={cn(TAP, "flex-1 md:min-w-36 md:flex-none")} onClick={() => setRefusing(true)}>{t(x.mine ? "الغي الطلب" : "ارفض")}</Button>
      </div>
      {refusing && <End x={x} who={who} onClose={() => setRefusing(false)} />}
    </div>
  );
}

/** Refusing asks why; taking back one's own doesn't. */
function End({ x, who, onClose }: { x: Request; who: string; onClose: () => void }) {
  const { t, tf } = useWords();
  const done = useDone();
  const [why, setWhy] = useState("");
  const run = useMutation({ mutationFn: () => endRequest(x.id, why.trim() || null), onSuccess: () => { done.ok(t(x.mine ? "الطلب اتلغى." : "الطلب اترفض.")); onClose(); }, onError: (e: Error) => { done.no(e); onClose(); } });
  const go = useOnce(run);
  return (
    <Box title={t(x.mine ? "تلغي الطلب؟" : "ترفض الطلب؟")} onClose={onClose} foot={<>
      <Button className={cn(TAP, "flex-1")} disabled={run.isPending || (!x.mine && !why.trim())} onClick={() => go()}>{t(x.mine ? "الغي الطلب" : "ارفض الطلب")}</Button>
      <button type="button" className={QUIET} onClick={onClose}>{t("لأ، سيبه")}</button></>}>
      {!x.mine && <><label className="grid gap-1.5 font-medium"><span>{t("ليه؟")}</span><textarea rows={3} maxLength={500} value={why} onChange={(e) => setWhy(e.target.value)} className="w-full resize-none rounded-lg border border-input bg-card px-3 py-2.5 text-base font-normal outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 md:text-sm" /></label>
        <p className="mt-2 text-[14px] text-muted-foreground">{tf("{who} هيقرا السبب.", { who })}</p></>}
    </Box>
  );
}

const HEAD = "px-3 py-2.5 text-start text-[13px] font-medium text-muted-foreground first:ps-4 last:pe-4 md:first:ps-5 md:last:pe-5";
const CELL = "px-3 py-3 align-top first:ps-4 last:pe-4 md:first:ps-5 md:last:pe-5";
const END = "text-end whitespace-nowrap tabular-nums";

function One({ x }: { x: Request }) {
  const { t, tf, items, name, apart, much, when, lang } = useWords();
  const [ending, setEnding] = useState(false);
  const answered = x.lines.some((l) => l.approved !== null), less = x.lines.filter((l) => l.approved !== null && D(l.approved).lt(l.asked)).length;
  const log: [string | null, string | null, ReactNode][] = [[x.asked_at, x.asked_by, t("طلب البضاعة")]];
  if (x.answered_at) log.push([x.answered_at, x.answered_by, x.status === "cancelled" ? t(x.refused ? "رفض الطلب" : "لغى الطلب") : less ? tf("وافق، وقلّل كمية {items}", { items: items(less) }) : t("وافق على الطلب")]);
  const acts = [x.may.prepare && <GoTo key="p" primary to={`${HOME}/new?request=${x.id}`}>{t("جهّزها")}</GoTo>, x.refused && x.mine && <GoTo key="a" to={`${HOME}/ask?again=${x.id}`}>{t("اطلبها تاني")}</GoTo>,
    x.may.cancel && <button key="c" type="button" className={QUIET} onClick={() => setEnding(true)}>{t("الغي الطلب")}</button>].filter(Boolean);
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-6xl">
      <Head back={HOME} title={x.number} sub={<Route from={x.from_place} to={x.to_place} />} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-5">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          {x.refused && x.reason && <Panel title={t("ليه اترفض")}><p className={cn(PAD, "whitespace-pre-line leading-relaxed [overflow-wrap:anywhere]")}>{x.reason}<span className="block text-[13px] text-muted-foreground">{apart(x.answered_by)} · {when(x.answered_at!)}</span></p></Panel>}
          <Panel title={t("البضاعة")} side={items(x.lines.length)}>
            <table className="w-full text-[15px] md:text-sm">
              <thead><tr className="border-b border-line"><th className={HEAD}>{t("الصنف")}</th><th className={cn(HEAD, "text-end")}>{t("اتطلب")}</th>{answered && <th className={cn(HEAD, "text-end")}>{t("اتوافق على")}</th>}</tr></thead>
              <tbody>{x.lines.map((l) => (
                <tr key={l.product_id} className="border-line [&+&]:border-t"><td className={cn(CELL, "font-medium [overflow-wrap:anywhere]")} lang={lang(name(l))}>{unbroken(name(l))}</td><td className={cn(CELL, END)}>{much(l.asked, l)}</td>
                  {answered && <td className={cn(CELL, END, l.approved !== null && D(l.approved).lt(l.asked) && "font-semibold text-warning-ink")}>{much(l.approved ?? 0, { unit: "" })}</td>}</tr>
              ))}</tbody>
            </table>
          </Panel>
          <Panel title={t("مين عمل إيه")}><ol className={cn(PAD, "grid gap-3 text-[14px]")}>{log.map(([at, by, text], i) => <li key={i} className="grid gap-x-4 md:grid-cols-[150px_minmax(0,1fr)]"><span className="text-[13px] text-muted-foreground">{at && when(at)}</span><span><b className="font-semibold">{apart(by)}</b> {text}</span></li>)}</ol></Panel>
        </div>
        <Panel title={t("التفاصيل")} side={<Asked of={x.refused ? "refused" : x.status} mine={x.mine} />}>
          <dl className="text-[14px]"><Sum label={t("من")}>{x.from_place.name}</Sum><Sum label={t("إلى")}>{x.to_place.name}</Sum></dl>
          {x.note && <p className={cn(PAD, "border-t border-line text-[14px] whitespace-pre-line [overflow-wrap:anywhere]")}>{x.note}</p>}
          {acts.length > 0 && <div className={cn(PAD, "grid gap-2 border-t border-line")}>{acts}</div>}
        </Panel>
      </div>
      {ending && <End x={{ ...x, mine: true }} who="" onClose={() => setEnding(false)} />}
    </div>
  );
}
