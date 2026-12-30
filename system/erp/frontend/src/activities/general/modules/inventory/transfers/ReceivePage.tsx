// Receiving: the numbers are what was sent, so nothing is typed when all of it came. A difference turns the
// button into the question behind it. Whoever receives sees no costs.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Navigate, useNavigate, useParams } from "react-router-dom";
import { Minus, Plus } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { isUnreachable } from "@/lib/api";
import { D, latinDigits } from "@/lib/format";
import { cn } from "@/lib/utils";
import { TwoReadings } from "@app/components/TwoReadings";
import { useConnection } from "@app/lib/connection";
import { newLocalId } from "@app/lib/offline";
import { readQuantity, readsTwoWays, stepped, unread } from "@app/lib/quantity";
import { useTenantNav } from "@app/lib/tenant";
import { unbroken } from "@app/lib/unbroken";
import { Failed, FOOT, Head, PAGE, Panel, ROW, TAP, Waiting } from "../stocktake/parts";
import { HOME, KEYS, type Line, receive, TOUCHED, type Transfer, useTransfer } from "./api";
import { Alert, HALF, halved, InCount, QTY, STEP, useOnce } from "./parts";
import { useWords } from "./words";

export default function ReceivePage() {
  const { id = "" } = useParams();
  const { t } = useWords();
  const { tenantTo } = useTenantNav();
  const q = useTransfer(id);
  if (q.isError && !q.data) return <Failed title={t("التحويل ما فتحش")} message={q.error.message} onRetry={() => void q.refetch()} />;
  if (!q.data) return <Waiting boxes={["h-12", "h-64"]} />;
  if (!q.data.may.receive) return <Navigate to={tenantTo(`${HOME}/${id}`)} replace />;
  // What was typed is about the transfer as he saw it: when it changed meanwhile, the page starts again.
  return <Receive key={q.data.version} x={q.data} />;
}

function Receive({ x }: { x: Transfer }) {
  const { t, tf, items, name, place, apart, much, when, lang } = useWords();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate(), qc = useQueryClient();
  const { toast } = useToast();
  const reachable = useConnection((s) => s.reachable);
  const waiting = x.lines.filter((l) => Number(l.on_the_way) > 0);
  const [got, setGot] = useState<Record<string, string>>(() => Object.fromEntries(waiting.map((l) => [l.id, D(l.on_the_way).toString()])));
  const [counted, setCounted] = useState<Record<string, boolean>>({});
  const [client] = useState(newLocalId);
  const n = (l: Line) => readQuantity(got[l.id], l.unit);
  const half = (l: Line) => halved(n(l), l.unit, l.on_the_way); // a slip, so neither short nor extra
  // A product in several batches is counted as one: asked once, on its first line with something in it.
  const asks = (l: Line) => !!l.counted_there_at && waiting.find((o) => o.product_id === l.product_id && n(o)?.gt(0))?.id === l.id;
  const less = waiting.filter((l) => !half(l) && n(l)?.lt(l.on_the_way)), more = waiting.filter((l) => !half(l) && n(l)?.gt(l.on_the_way));
  const bad = waiting.some((l) => { const v = n(l); return !v || v.lt(0) || half(l) || (asks(l) && counted[l.product_id] === undefined); });
  const none = waiting.every((l) => n(l)?.isZero());

  const run = useMutation({
    mutationFn: (more_coming: boolean) => receive(x.id, { version: x.version, more_coming, client_id: client, lines: waiting.map((l) => ({ line_id: l.id, qty: n(l)!.toString(), in_count: counted[l.product_id] ?? null })) }),
    onSuccess: (r) => {
      for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] });
      const unknown = new Set(r.lines.filter((l) => !l.known_there).map((l) => l.product_id));
      const uncounted = new Set(waiting.filter((l) => n(l)?.gt(0) && unknown.has(l.product_id)).map((l) => l.product_id)).size;
      toast("success", r.status === "short" ? t("اتسجل. الإدارة هتشوف الفرق.")
        : uncounted ? tf("استلمتها. لسه ما اتجردش في الفرع: {items}. الكمية هتبان بعد الجرد.", { items: items(uncounted) }) : t("استلمتها. بقت في رصيد الفرع."));
      navigate(tenantTo(uncounted && r.status !== "short" ? `${HOME}/${x.id}` : HOME)); // where it can be counted
    },
    onError: (e: Error) => {
      toast("error", isUnreachable(e) ? t("مفيش نت. الأرقام اللي كتبتها هنا، وتقدر تستلم لما النت يرجع.") : e.message);
      if (!isUnreachable(e)) void qc.invalidateQueries({ queryKey: KEYS.one(x.id) });
    },
  });
  const go = useOnce(run);
  const button = (label: string, rest = false, main = !rest) => (
    <Button variant={main ? "default" : "outline"} className={cn(TAP, "flex-1 md:min-w-44 md:flex-none")} disabled={bad || run.isPending} onClick={() => go(rest)}>{t(label)}</Button>
  );
  const vars = { who: apart(x.sent_by), when: when(x.sent_at) };
  return (
    <div className={cn(PAGE, "md:max-w-2xl")}>
      <Head back={HOME} title={t("استلم البضاعة")} sub={<>{tf("من {place}", { place: place(x.from_place) })} · <bdi dir="ltr">{x.number}</bdi></>} />
      <p className="text-[15px] leading-relaxed text-muted-foreground md:text-sm">{x.carrier ? tf("بعتها {who}، {when}، مع {carrier}. عِدّها، وغيّر الرقم لو مختلف.", { ...vars, carrier: apart(x.carrier) }) : tf("بعتها {who}، {when}. عِدّها، وغيّر الرقم لو مختلف.", vars)}</p>
      {!reachable && <Alert>{t("مفيش نت. الأرقام اللي كتبتها هنا، وتقدر تستلم لما النت يرجع.")}</Alert>}
      <Panel><ul>{waiting.map((l) => {
        const v = n(l), off = v ? v.minus(l.on_the_way) : null, differs = !!off && !off.isZero() && !half(l);
        const step = (by: number) => setGot((all) => ({ ...all, [l.id]: stepped(all[l.id], l.unit, by) }));
        return (
          <li key={l.id} className={cn(ROW, "grid gap-2 px-4 py-3 md:px-5", (differs || asks(l)) && "bg-warning/10")}>
            <div className="flex items-center gap-2">
              <span className="min-w-0 flex-1"><b className="block font-semibold leading-snug [overflow-wrap:anywhere]" lang={lang(name(l))}>{unbroken(name(l))}</b>
                <small className="block text-[13px] text-muted-foreground">{[tf("اتبعت {n}", { n: much(l.on_the_way, l) }), l.batch_number && tf("تشغيلة {n}", { n: apart(l.batch_number) })].filter(Boolean).join(" · ")}</small></span>
              <button type="button" className={STEP} aria-label={`${t("أقل")}: ${name(l)}`} disabled={!v?.gt(0)} onClick={() => step(-1)}><Minus className="size-[18px]" aria-hidden /></button>
              <Input className={cn(QTY, "w-16 bg-card md:w-20")} dir="ltr" inputMode="decimal" autoComplete="off" value={got[l.id]} aria-invalid={!v || half(l) || undefined} aria-label={tf("اللي وصل من {name}", { name: name(l) })} onChange={(e) => setGot((all) => ({ ...all, [l.id]: latinDigits(e.target.value) }))} />
              <button type="button" className={STEP} aria-label={`${t("أكتر")}: ${name(l)}`} disabled={unread(got[l.id], l.unit)} onClick={() => step(1)}><Plus className="size-[18px]" aria-hidden /></button>
            </div>
            {readsTwoWays(got[l.id], l.unit) && <TwoReadings typed={got[l.id]} unit={l.unit} onPick={(qty) => setGot((all) => ({ ...all, [l.id]: qty }))} />}
            {!v && !readsTwoWays(got[l.id], l.unit) && <p className="text-[14px] text-destructive-ink">{t("اكتب وصل كام. لو موصلش حاجة، اكتب صفر.")}</p>}
            {half(l) && <p className="text-[14px] text-destructive-ink">{unbroken(tf(HALF, { name: apart(name(l)) }))}</p>}
            {asks(l) && <InCount at={l.counted_there_at!} answer={counted[l.product_id]} onAnswer={(yes) => setCounted((all) => ({ ...all, [l.product_id]: yes }))} />}
            {differs && <p className="text-[14px] text-warning-ink">{tf(off.lt(0) ? "ناقص {n}" : "زيادة {n}", { n: much(off.abs().toString(), l) })}</p>}
          </li>
        );
      })}</ul></Panel>
      <div className={cn(FOOT, "flex-wrap items-center md:justify-end")}>
        {less.length > 0 && <p aria-live="polite" className="basis-full text-[14px] leading-relaxed text-muted-foreground md:flex-1 md:basis-0"><b className="font-semibold text-warning-ink">{tf("ناقص من {items}.", { items: items(less.length) })}</b> {!none && t("الباقي لسه جاي، ولا ده كل اللي وصل؟")}</p>}
        {!less.length && more.length > 0 && <p aria-live="polite" className="basis-full text-[14px] leading-relaxed text-muted-foreground md:flex-1 md:basis-0"><b className="font-semibold text-warning-ink">{tf("زيادة في {items}.", { items: items(more.length) })}</b> {t("الزيادة هتستنى قرار الإدارة قبل ما تتباع.")}</p>}
        {less.length ? <>{button(none ? "موصلش حاجة" : "ده كل اللي وصل")}{!none && button("الباقي لسه جاي", true)}</> : button(more.length ? "استلمتها" : "وصل كله")}
      </div>
    </div>
  );
}
