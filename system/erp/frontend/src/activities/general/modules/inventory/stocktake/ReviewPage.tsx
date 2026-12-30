// A stocktake to review and approve, and once approved its record (RecordPage). A shop's first count is
// a list of what he has: no expected numbers, no differences, no red or green.
import { type ReactNode, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, ClipboardCheck } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Checkbox } from "@/components/kit/checkbox";
import { useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";
import { movementLabel } from "../lib";
import { approve, cancel, type Decision, decide, KEYS, type Left, type Line, type Phone, recount, type Review, useHistory, useReview, useStocktake } from "./api";
import { HeldHere } from "./HeldHere";
import { HOME as TRANSFERS, SEE } from "../transfers/api";
import { Changes, Coming, Haves } from "./lists";
import { Box, Failed, FOOT, GoTo, Head, Notice, Num, PAD, PAGE, Panel, ROW, Signed, SignedMoney, SMALL, Sum, TAP, Waiting } from "./parts";
import { LateCounts, Record } from "./RecordPage";
import { useQueue } from "./queue";
import { countUrl, HOME } from "./StocktakesPage";
import { useSender } from "./useCounting";
import { num, useWords } from "./words";

export default function ReviewPage() {
  const { id = "" } = useParams();
  const { t, tf, items, title, name, names, joined, money, worth, lang, phone, when } = useWords();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  const client = useQueryClient();
  const { toast } = useToast();
  const me = useAuth((x) => x.user?.id);
  const sender = useSender(); // his own counts, if this device still holds some
  const stocktake = useStocktake(id), review = useReview(id);
  const [box, setBox] = useState<Line | "nones" | "approve" | "cancel" | null>(null);
  const [busy, setBusy] = useState(false);
  const [just, setJust] = useState(false);
  const [without, setWithout] = useState(""); // the phones he said he approves without: another one asks again
  const s = stocktake.data, r = review.data;

  if (review.isError && !r) return <Failed back={HOME} title={t("الجرد ما فتحش")} message={(review.error as Error).message} onRetry={() => { void review.refetch(); void stocktake.refetch(); }} />;
  if (!r || !s) return <Waiting boxes={["h-12", "h-40", "h-96"]} />;
  if (r.status === "approved") return <Record s={s} r={r} just={just} />;
  if (r.status === "cancelled") return <div className="grid gap-4"><Head back={HOME} title={tf("جرد رقم {n}", { n: s.number })} sub={title(s)} /><Panel><p className={cn(PAD, "text-[15px]")}>{t("الجرد ده اتلغى. الرصيد ما اتغيّرش.")}</p></Panel><LateCounts r={r} /></div>;

  const put = (next: Review) => client.setQueryData(KEYS.review(id), next);
  /** Runs one step; what the server refuses is said, and the review is read again. */
  const act = async (step: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await step();
    } catch (e) {
      toast("error", e instanceof ApiError || e instanceof Error ? t(e.message) : String(e));
      await review.refetch();
    } finally {
      setBusy(false);
    }
  };
  const choose = (product: string, decision: Decision, counted?: string) => act(async () => { put(await decide(id, [{ product_id: product, decision, ...(counted !== undefined && { counted }) }])); setBox(null); });
  const right = (l: Line) => choose(l.product_id, "keep", l.counted); // of the number he sees: another count of it asks again
  const again = (product: string) => act(async () => {
    await recount(id, product);
    void client.invalidateQueries({ queryKey: KEYS.one(id) });
    navigate(tenantTo(`${countUrl(id)}?product=${product}`));
  });
  const yes = () => act(async () => {
    const mine = () => useQueue.getState().entries.filter((e) => e.stocktake_id === id && e.user_id === me && !e.refused).length;
    if (mine()) await sender.send();
    if (mine()) throw new Error(t("اللي عدّيته على الجهاز ده لسه ما وصلش. استنى النت واعتمد تاني."));
    setBox(null);
    const next = await approve(id, r.version, r.phones.length > 0 || !r.phones_known);
    setJust(true);
    put(next);
    window.scrollTo(0, 0);
    await client.invalidateQueries({ predicate: (q) => !(q.queryKey[0] === "stocktakes" && q.queryKey[2] === "review") });
  });
  const stop = () => act(async () => {
    await cancel(id);
    await client.invalidateQueries({ queryKey: KEYS.all });
    navigate(tenantTo(HOME));
  });

  const phones = r.phones, asked = `${r.phones_known}${phones.map((p) => p.user_id + p.device_id).join()}`, doubt = phones.length > 0 || !r.phones_known, agreed = !doubt || without === asked;
  const told = (p: Phone) => tf("{who} ({phone})", { who: names([p.full_name]), phone: phone(p.kind) });
  const who = (user: string) => r.people.find((p) => p.user_id === user)?.full_name ?? "";
  /** «منى عدّت 5», with the phone when the same person counted it on two. */
  const place = (l: Line) => (p: Line["parts"][number]) => tf(p.kind && l.parts.filter((x) => x.user_id === p.user_id).length > 1 ? "{who} عدّ {n} على {phone}" : "{who} عدّ {n}", { who: names([who(p.user_id)]), n: num(p.qty), phone: phone(p.kind ?? "unknown") });
  const first = r.lines.filter((l) => l.status === "first"), changed = r.lines.filter((l) => !l.first && (l.status === "difference" || l.status === "none_left"));
  const gone = r.left.filter((l) => l.none_left), left = r.left.filter((l) => !l.none_left), skipped = r.lines.filter((l) => l.status === "skipped");
  const posted = r.lines.filter((l) => l.status !== "look" && l.status !== "skipped");
  const noPrice = posted.filter((l) => l.needs_price).length, noCost = posted.filter((l) => l.needs_cost).length, missing = posted.filter((l) => l.needs_price || l.needs_cost).length;
  const unsure = r.lines.filter((l) => l.ask === "none_left_phones_out"), looks = r.lines.filter((l) => l.status === "look" && l.ask !== "none_left_phones_out"), slips = r.lines.filter((l) => l.ask === "slip"), pairs = r.lines.filter((l) => l.ask === "two_people");
  const arriving = posted.filter((l) => !l.first && l.coming.length).length; // a surplus that may be a transfer's goods
  const net = Number(r.totals.short.value) + Number(r.totals.over.value);
  const small = (label: string, onClick: () => void, plain?: boolean) => <Button key={label} variant={plain ? "ghost" : "outline"} className={SMALL} disabled={busy} onClick={onClick}>{label}</Button>;
  const askAgain = (l: Line) => small(t("عِدّه تاني"), () => again(l.product_id));
  const asks: ReactNode[] = [
    ...(!r.phones_known ? [<Ask key="unknown" title={t("مش معروف لو فيه جهاز لسه ما خلّصش")} text={t("الجرد ده بدأ قبل ما السيستم يعرف الأجهزة اللي بتعدّ. اسأل كل اللي عدّوا: يفتحوا الجرد وهم متوصلين بالنت لحد ما يبان «محفوظ»، وبعدها اعتمد.")}>{null}</Ask>] : []),
    ...(phones.length ? [<Ask key="phones" title={t(phones.length > 1 ? "أجهزة لسه ما خلّصتش عد" : "جهاز لسه ما خلّصش عد")} text={t("اللي لسه عليها مش داخل في الأرقام دي. لو اعتمدت من غيرها، الرصيد ممكن يطلع ناقص. الأحسن تفتح الجرد وهي متوصلة بالنت وتدوس «خلّصت».")}>
      <ul className="grid gap-1.5 text-[14px] lg:text-end">{phones.map((p) => <li key={p.user_id + p.device_id}><b className="font-semibold">{told(p)}</b><small className="block text-[13px] text-muted-foreground">{[tf("آخر اتصال {when}", { when: when(p.last_seen_at) }), p.waiting > 0 ? tf("عليه {n} ما اتبعتش", { n: num(p.waiting) }) : !p.last_entry_at && t("لسه ما وصلش منه حاجة")].filter(Boolean).join(" · ")}</small></li>)}</ul></Ask>] : []),
    ...looks.map((l) => <Ask key={l.product_id} title={name(l)} text={t(l.ask === "sold_more_than_counted" ? "اتباع منه بعد العد أكتر من اللي اتعدّ. غالباً في منه في مكان تاني." : "اتباع منه وانتو بتعدّوه، فالعد مش مؤكد. مش هيتعتمد غير لو عدّيته تاني أو قلت إن العد صح.")}>{askAgain(l)}{small(t("التفاصيل"), () => setBox(l), true)}</Ask>),
    ...slips.map((l) => <Ask key={l.product_id} title={name(l)} text={l.first ? tf("مكتوب {n}. الرقم ده صح؟", { n: num(l.counted) }) : tf("عدّيتوا {n}، والمفروض {expected}. الرقم ده صح؟", { n: num(l.counted), expected: num(l.expected ?? 0) })}>{askAgain(l)}{small(t("الرقم صح"), () => right(l))}</Ask>),
    ...pairs.map((l) => <Ask key={l.product_id} title={name(l)} text={tf(l.expected === null ? "{list}. لو من مكانين يبقوا {n}، ولو نفس المكان عِدّه تاني." : "{list}، والمفروض {expected}. لو من مكانين يبقوا {n}، ولو نفس المكان عِدّه تاني.", { list: joined(l.parts.map(place(l))), n: num(l.counted), expected: num(l.expected ?? 0) })}>{askAgain(l)}{small(t("من مكانين"), () => right(l))}</Ask>),
    ...(missing ? [<Ask key="missing" title={tf("ناقص سعر أو تكلفة: {items}", { items: items(missing) })} text={[noPrice && tf("من غير سعر: {items}. مفيش بيع على الكاشير لحد ما تكتبه.", { items: items(noPrice) }), noCost && tf("من غير تكلفة: {items}. القيمة مش محسوبة لسه.", { items: items(noCost) }), t("ينفع بعد الاعتماد.")].filter(Boolean).join(" ")}><GoTo to={`${HOME}/unfinished?from=${id}`} className={SMALL}>{t("كمّل دول")}</GoTo></Ask>] : []),
  ];
  const label = t(r.first_time ? "ده اللي عندي" : "اعتمد الجرد");

  if (!r.lines.length) return (
    <div className="grid gap-4"><Head back={HOME} title={t("راجع اللي اتعدّ")} sub={title(s)} />
      <Notice icon={<ClipboardCheck className="size-8" aria-hidden />} title={t("لسه مفيش عدّ يتراجع.")}><GoTo primary to={countUrl(id)}>{t("كمّل العد")}</GoTo><Button variant="ghost" className={TAP} onClick={() => setBox("cancel")}>{t("الغي الجرد")}</Button></Notice>
      {box === "cancel" && <Cancel busy={busy} onYes={stop} onClose={() => setBox(null)} />}</div>
  );
  return (
    <div className={cn(PAGE, "md:max-w-6xl")}>
      <Head back={HOME} title={t(r.first_time ? "راجع اللي اتعدّ" : "راجع الفرق")} sub={`${title(s)} · ${s.warehouse_name}`} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-5">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <HeldHere stocktake={id} />
          {asks.length > 0 && <Panel tone="ask" title={<><CircleAlert className="size-[18px]" aria-hidden />{t("بصّ على دول الأول")}</>}><ul>{asks}</ul></Panel>}
          {unsure.length > 0 && <Panel tone="ask" title={t(phones.length ? "قلت مفيش منهم، وفيه جهاز لسه ما خلّصش" : "قلت مفيش منهم، وممكن يكون فيه جهاز لسه ما خلّصش")} side={items(unsure.length)}>
            <p className={cn(PAD, "text-[14px] text-muted-foreground")}>{t("ممكن يكونوا معدودين عليه. مش هيتصفّر غير اللي تأكّده هنا، واحد واحد.")}</p>
            <ul className="border-t border-line">{unsure.map((l) => <li key={l.product_id} className={cn(ROW, "flex min-h-14 flex-wrap items-center gap-2 px-4 py-2 md:px-5")}>
              <span className="min-w-0 flex-1 basis-40"><b className="font-semibold [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</b>{l.expected !== null && <small className="block text-[13px] text-muted-foreground">{tf("على السيستم {n}", { n: num(l.expected) })}</small>}</span>
              {small(t("فعلاً مفيش"), () => choose(l.product_id, "gone"))}{small(t("سيبه زي ما هو"), () => choose(l.product_id, null), true)}</li>)}</ul></Panel>}
          {first.length > 0 && <Panel title={t(r.first_time ? "اللي عندك" : "اتعدّوا لأول مرة")} side={items(first.length)}><Haves lines={first} onOpen={setBox} /></Panel>}
          {!r.first_time && <Panel title={t("الفرق، الأكبر الأول")} side={items(changed.length)}>
            {changed.length ? <Changes lines={changed} who={who} onOpen={(l) => l.status !== "none_left" && setBox(l)} onRecount={(l) => again(l.product_id)} /> : <p className={cn(PAD, "text-[15px] text-muted-foreground")}>{t("مفيش ولا فرق. كل اللي اتجرد قبل كده مطابق.")}</p>}</Panel>}
          {skipped.length > 0 && <Panel title={t("هتسيبهم زي ما هم")}><ul>{skipped.map((l) => <li key={l.product_id} className={cn(ROW, "flex min-h-14 items-center gap-3 px-4 py-2 md:px-5")}><b className="min-w-0 flex-1 font-semibold [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</b>{small(t("رجّعه"), () => choose(l.product_id, null))}</li>)}</ul></Panel>}
          {r.left.length > 0 && <Panel title={tf("محدش عدّ: {items}", { items: items(r.left.length) })}>
            <div className={cn(PAD, "grid gap-3 text-[15px] md:text-sm")}><p>{t(r.first_time ? "عِدّهم في أي وقت. لحد ساعتها بيتباعوا عادي." : "هيفضلوا زي ما هم. مش هيتصفّروا لوحدهم.")}</p>
              {gone.length > 0 && <p className="font-semibold">{tf("قلت إن مفيش من: {items}.", { items: items(gone.length) })}</p>}
              <div className="flex flex-wrap gap-2"><Button variant="outline" className={cn(TAP, "h-auto min-h-12 whitespace-normal py-2 md:min-h-10")} onClick={() => setBox("nones")}>{t("شوفهم وقول لو حاجة خلصت")}</Button><GoTo to={countUrl(id)} className="border-transparent bg-transparent">{t("كمّل عدّهم")}</GoTo></div></div></Panel>}
          <Button variant="ghost" className={cn(TAP, "justify-self-start text-muted-foreground")} onClick={() => setBox("cancel")}>{t("الغي الجرد")}</Button>
        </div>
        <aside className="grid gap-4 lg:sticky lg:top-24">
          <Panel title={t("لما تعتمد")}>
            <dl className="text-[14px]">
              {first.length > 0 && <Sum strong={r.first_time} label={t(r.first_time ? "قيمة اللي عندك" : "أول مرة")} n={r.totals.first.products}><span className="whitespace-nowrap">{worth(r.totals.first.value)}</span></Sum>}
              {!r.first_time && <>
                <Sum label={t("ناقص")} n={r.totals.short.products} tone="text-destructive-ink"><SignedMoney value={r.totals.short.value} /></Sum>
                <Sum label={t("زيادة")} n={r.totals.over.products} tone="text-success-ink"><SignedMoney value={r.totals.over.value} /></Sum>
                <Sum strong label={t("صافي الفرق")}><SignedMoney value={net} /></Sum>
                <Sum label={t("مطابق")}>{items(r.totals.same)}</Sum>
              </>}
            </dl>
            {first.length > 0 && <p className={cn(PAD, "border-t border-line text-[13px] text-muted-foreground")}>{t("أول جرد بيبقى رصيد أول المدة، مش مكسب.")}</p>}
            <div className="hidden px-5 pb-5 lg:block"><Button className={cn(TAP, "w-full")} disabled={busy || !posted.length} onClick={() => setBox("approve")}>{label}</Button></div>
          </Panel>
        </aside>
      </div>
      <div className={cn(FOOT, "lg:hidden")}><Button className={cn(TAP, "flex-1")} disabled={busy || !posted.length} onClick={() => setBox("approve")}>{label}{(!r.first_time || Number(r.totals.first.value) > 0) && <span className="opacity-85">· {r.first_time ? money(r.totals.first.value) : <SignedMoney value={net} />}</span>}</Button></div>

      {box && typeof box === "object" && <Details id={id} line={box} busy={busy} onAgain={() => again(box.product_id)} onChoose={(d) => (d === "keep" ? right(box) : choose(box.product_id, d))} onClose={() => setBox(null)} />}
      {box === "nones" && <Nones left={r.left} busy={busy} onClose={() => setBox(null)} onSave={(list) => act(async () => { if (list.length) put(await decide(id, list)); setBox(null); })} />}
      {box === "cancel" && <Cancel busy={busy} onYes={stop} onClose={() => setBox(null)} />}
      {box === "approve" && (
        <Box title={t(r.first_time ? "ده اللي عندك؟" : "تعتمد الجرد؟")} onClose={() => setBox(null)} foot={<><Button className={cn(TAP, "flex-1")} disabled={busy || !agreed} onClick={yes}>{t(r.first_time ? "أيوه، اعتمد" : "اعتمد")}</Button><Button variant="ghost" className={TAP} onClick={() => setBox(null)}>{t("لسه")}</Button></>}>
          <ul className="grid gap-2.5">
            {r.first_time ? <li>{tf(Number(r.totals.first.value) ? "هيتسجل {items} بالعدد اللي عدّيتوه، والقيمة {value}." : "هيتسجل {items} بالعدد اللي عدّيتوه.", { items: items(r.totals.first.products), value: money(r.totals.first.value) })}</li> : <>
              {changed.length > 0 && <li>{tf("رصيد {items} هيتعدّل.", { items: items(changed.length) })}</li>}
              {r.totals.first.products > 0 && <li>{tf("هيتسجل رصيد أول المدة لـ{items}.", { items: items(r.totals.first.products) })}</li>}</>}
            {left.length + looks.length + unsure.length + skipped.length > 0 && <li>{tf(r.first_time ? "لسه ما اتجردش: {items}. البيع شغال عادي." : "هيفضل زي ما هو: {items}.", { items: items(left.length + looks.length + unsure.length + skipped.length) })}</li>}
            {slips.length > 0 && <li className="font-semibold text-warning-ink">{tf("أرقام شكلها غلط: {items}. بصّ عليها قبل ما تعتمد.", { items: items(slips.length) })}</li>}
            {arriving > 0 && <li className="font-semibold text-warning-ink">{tf("زيادة ممكن تكون بضاعة تحويل: {items}. بصّ عليها قبل ما تعتمد.", { items: items(arriving) })}</li>}
          </ul>
          {doubt && <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-xl border border-warning/50 bg-warning/10 px-4 py-3">
            <Checkbox className="mt-0.5 size-5 bg-card" checked={agreed} onCheckedChange={(on) => setWithout(on ? asked : "")} />
            <span className="min-w-0"><b className="block font-semibold">{t(!r.phones_known ? "هوافق من غير أي عدّ لسه ما وصلش" : phones.length > 1 ? "هوافق من غير اللي عليهم" : "هوافق من غير اللي عليه")}</b>
              {phones.map((p) => <span key={p.user_id + p.device_id} className="block text-[14px] leading-relaxed">{told(p)}</span>)}
              <span className="block text-[14px] leading-relaxed">{t("اللي هيوصل بعد كده مش هيغيّر الرصيد لوحده: هتقرر فيه صنف صنف.")}</span></span></label>}
          <p className="mt-4 text-[14px] text-muted-foreground">{t("بيتسجل باسمك وما بيتمسحش. لو طلع رقم غلط، اجرد الصنف تاني.")}</p>
        </Box>
      )}
    </div>
  );
}

function Ask({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <li className="grid gap-2.5 border-line px-4 py-3.5 md:px-5 lg:grid-cols-[minmax(0,1fr)_auto] lg:items-center [&+&]:border-t">
      <div><b className="font-semibold [overflow-wrap:anywhere]">{title}</b><p className="text-[14px] leading-relaxed text-muted-foreground">{text}</p></div>
      {children && <div className="flex flex-wrap gap-2">{children}</div>}
    </li>
  );
}

function Cancel({ busy, onYes, onClose }: { busy: boolean; onYes: () => void; onClose: () => void }) {
  const { t } = useWords();
  return (
    <Box title={t("تلغي الجرد؟")} onClose={onClose} foot={<><Button variant="destructive" className={cn(TAP, "flex-1")} disabled={busy} onClick={onYes}>{t("أيوه، الغيه")}</Button><Button variant="ghost" className={TAP} onClick={onClose}>{t("لسه")}</Button></>}>
      <p>{t("الرصيد مش هيتغيّر، واللي اتعدّ مش هيتحسب. الأصناف الجديدة هتفضل موجودة.")}</p>
    </Box>
  );
}

function Nones({ left, busy, onSave, onClose }: { left: Left[]; busy: boolean; onSave: (changed: { product_id: string; decision: Decision }[]) => void; onClose: () => void }) {
  const { t, tf, name, shelf, lang } = useWords();
  const [ticked, setTicked] = useState(() => new Set(left.filter((l) => l.none_left).map((l) => l.product_id)));
  const save = () => onSave(left.filter((l) => l.none_left !== ticked.has(l.product_id)).map((l) => ({ product_id: l.product_id, decision: ticked.has(l.product_id) ? "none" as const : null })));
  return (
    <Box tall title={t("حاجة منهم خلصت؟")} onClose={onClose} foot={<Button className={cn(TAP, "flex-1")} disabled={busy} onClick={save}>{t("تمام")}</Button>}>
      <p className="text-muted-foreground">{t("علّم على اللي مفيش منه خالص. الباقي هيفضل زي ما هو.")}</p>
      <ul className="-mx-5 mt-2">{left.map((l) => (
        <li key={l.product_id} className={ROW}><label className="flex min-h-14 cursor-pointer items-center gap-3 px-5 py-2 hover:bg-background">
          <Checkbox className="size-5" checked={ticked.has(l.product_id)} onCheckedChange={(on) => setTicked((s) => { const next = new Set(s); if (on) next.add(l.product_id); else next.delete(l.product_id); return next; })} />
          <span className="min-w-0"><span className="block font-medium [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</span><small className="block text-[13px] text-muted-foreground">{[shelf(l.shelf_number), l.recorded === null ? t("لسه ما اتجردش") : tf("على السيستم {n}", { n: num(l.recorded) })].filter(Boolean).join(" · ")}</small></span>
        </label></li>
      ))}</ul>
    </Box>
  );
}

function Details({ id, line: l, busy, onAgain, onChoose, onClose }: { id: string; line: Line; busy: boolean; onAgain: () => void; onChoose: (d: Decision) => void; onClose: () => void }) {
  const { t, tf, name, money } = useWords();
  const events = useHistory(id, l.product_id);
  const sees = useAuth((s) => s.can)(SEE);
  const look = l.ask === "sold_while_counting", moved = l.on_hand !== l.counted;
  const cell = (label: string, value: ReactNode, tone?: string) => <div className="px-3 py-2.5 [&+&]:border-s [&+&]:border-line"><dt className="text-[13px] text-muted-foreground">{label}</dt><dd className={cn("font-semibold", tone)}>{value}</dd></div>;
  const say = (what: string, n: string, who: string | null) =>
    what === "typed" ? tf("{who}: كتب {n}", { who: who ?? "", n }) : what === "scanned" ? tf("{who}: مسح {n}", { who: who ?? "", n }) : what === "sale" ? tf("اتباع {n}", { n }) : tf("{what} {n}", { what: t(movementLabel(what).label), n });
  return (
    <Box title={name(l)} onClose={onClose} foot={<>
      <Button className={cn(TAP, "flex-1")} disabled={busy} onClick={onAgain}>{t("عِدّه تاني")}</Button>
      {look && <Button variant="outline" className={TAP} disabled={busy} onClick={() => onChoose("keep")}>{t("العد صح")}</Button>}
      <Button variant="ghost" className={TAP} disabled={busy} onClick={() => onChoose("skip")}>{t("سيبه زي ما هو")}</Button></>}>
      <dl className="grid grid-cols-3 rounded-lg border border-line">
        {l.first ? <>{cell(t("عندك دلوقتي"), <Num>{l.on_hand}</Num>)}{cell(t("التكلفة"), Number(l.unit_cost) ? money(l.unit_cost) : t("لسه"))}{cell(t("الإجمالي"), Number(l.unit_cost) ? money(l.value) : "—")}</>
          : <>{cell(t("العد"), <Num>{l.counted}</Num>)}{cell(t("المفروض وقتها"), <Num>{l.expected ?? 0}</Num>)}{cell(t("الفرق"), <Signed value={l.difference ?? 0} />, Number(l.difference) < 0 ? "text-destructive-ink" : Number(l.difference) > 0 ? "text-success-ink" : "")}</>}
      </dl>
      {l.coming.length > 0 && <div className="mt-4 rounded-lg bg-warning/10 px-3 py-2"><Coming line={l} className="text-[14px]" />
        {sees && <div className="mt-2 flex flex-wrap gap-2">{l.coming.filter((c) => !c.received).map((c) => <GoTo key={c.transfer_id} to={`${TRANSFERS}/${c.transfer_id}`}>{tf("افتح التحويل {number}", { number: c.number })}</GoTo>)}</div>}</div>}
      <ol className="my-4 grid gap-2.5 text-[14px]" aria-busy={events.isLoading}>
        {events.isLoading && <li className="h-5 w-2/3 animate-pulse rounded bg-muted" />}
        {events.isError && <li className="text-destructive-ink">{(events.error as Error).message}</li>}
        {events.data?.map((e, i) => <li key={i} className="flex gap-3"><span className="w-20 shrink-0 text-muted-foreground">{formatTime(e.at)}</span><span className={cn("min-w-0", e.who === null && "font-medium text-primary")}>{say(e.what, num(e.qty), e.who)}{e.ref && <span className="text-muted-foreground"> · {tf("فاتورة {ref}", { ref: "" }).trim()} <bdi dir="ltr">{e.ref}</bdi></span>}</span></li>)}
      </ol>
      {look ? <p className="rounded-lg bg-warning/10 px-3 py-2 text-[14px] text-warning-ink">{t("البيعة حصلت قريب من وقت العد، فمش معروف هي قبله ولا بعده. عِدّه تاني أضمن.")}</p>
        : l.status !== "look" && <p className="text-[14px] text-muted-foreground">{tf(moved ? "اللي اتحرك بعد العد محسوب: عندك منه {n}." : "لما تعتمد، رصيده هيبقى {n}.", { n: num(l.on_hand) })}</p>}
    </Box>
  );
}
