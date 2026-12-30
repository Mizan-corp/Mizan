// Counting: scan or type, one product after another. What is counted is on this device at once and
// reaches the server by itself; the recorded number shows only to who may see it.
import { type FormEvent, useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { Check, CloudOff, Eye, Minus, Plus, ScanBarcode, Search, X } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { D, formatTime } from "@/lib/format";
import { sound } from "@/lib/sound";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { TwoReadings } from "@app/components/TwoReadings";
import { asCode, useBarcodeReader } from "@app/lib/barcodeReader";
import { useConnection } from "@app/lib/connection";
import { newLocalId } from "@app/lib/offline";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { useTenantNav } from "@app/lib/tenant";
import { parseNumber } from "../lib";
import { APPROVE, type NewProduct, sayDone, useStocktake } from "./api";
import { Alert, Box, Failed, FOOT, Head, Num, PAGE, Panel, PAD, Signed, TAP, Waiting } from "./parts";
import { useEarlyScans } from "./early";
import { HeldHere } from "./HeldHere";
import { phoneId, UNNAMED } from "./phone";
import { forgetRefused, type Pending, useQueue } from "./queue";
import { blank, byCode, type Counted, isCounted, lateSums, looksLikeBarcode, search, total } from "./tally";
import { useCounting } from "./useCounting";
import { num, useWords } from "./words";

const STEP = "grid size-14 place-items-center rounded-full border border-input bg-card transition-colors hover:bg-background disabled:opacity-40 md:size-16";
const FIELD = "h-12 text-base md:h-11";

export default function CountPage() {
  const { id = "" } = useParams();
  const { t, tf, items, title, name, names, shelf, unit, lang, phone } = useWords();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  const { toast } = useToast();
  const stocktake = useStocktake(id);
  const c = useCounting(id);
  const early = useEarlyScans(id, c.me);
  const owner = useAuth((s) => s.can)(APPROVE);
  const myName = useAuth((s) => s.user?.full_name ?? "");
  const reachable = useConnection((s) => s.reachable);
  const { unsafe, error, late } = useQueue();
  const [asked] = useSearchParams(); // the product a recount was asked for
  const [current, setCurrent] = useState<string | null>(() => asked.get("product"));
  const [adding, setAdding] = useState<{ code: string | null; name?: string } | null>(null);
  const [box, setBox] = useState<"type" | "search" | "left" | "finish" | null>(null);
  const [query, setQuery] = useState("");
  const [peek, setPeek] = useState(false);
  const [hit, setHit] = useState(0);
  const field = useRef<HTMLInputElement>(null);

  const s = stocktake.data, all = [...c.products.values()];
  const known = all.some((x) => x.recorded !== null); // a branch never counted has no number to show
  const counted = all.filter(isCounted).sort((a, b) => (b.last_at ?? "").localeCompare(a.last_at ?? ""));
  const left = all.filter((p) => p.planned && !isCounted(p));
  const planned = all.some((p) => p.planned);
  const p = c.find(current);

  const show = (product: string) => { setCurrent(product); setAdding(null); setBox(null); setPeek(false); };
  const plus = (product: Counted) => {
    c.count(product, "add", "1");
    sound.scan();
    setHit((n) => n + 1);
    show(product.id);
  };
  const scan = (text: string) => {
    const code = asCode(text);
    if (!code) return;
    const found = byCode(c.products.values(), code);
    if (found) return plus(found);
    sound.error();
    setBox(null);
    setAdding({ code });
  };
  const typed = (text: string) => {
    if (byCode(c.products.values(), text) || looksLikeBarcode(text)) return scan(text);
    if (!text.trim()) return;
    if (all.length) { setQuery(text); setBox("search"); } else setAdding({ code: null, name: text.trim() });
  };
  const ready = !!c.query.data && !!s, closed = !!s && s.status !== "open" && !c.waiting;
  const read = (code: string, sure: boolean) => {
    const known = byCode(c.products.values(), code);
    if (known || (sure && !closed)) return scan(code);
    sound.error();
    toast("error", sure ? tf("الجرد ده اتقفل، والباركود {code} مش عليه.", { code }) : t("الباركود ما اتقراش كله. امسحه تاني."));
  };
  useBarcodeReader((code, sure) => {
    if (ready) return read(code, sure);
    sound.scan();
    early.hold({ code, sure });
  }, { enabled: box !== "finish" });
  // One at a time: a barcode nobody knows waits for its name before the next is counted.
  useEffect(() => {
    if (!ready || adding || box || !early.waiting) return;
    const first = early.next();
    if (first) read(first.code, first.sure);
  });

  const add = (text: string, qty: string, code: string | null) => {
    const product: NewProduct = { id: newLocalId(), name: text, barcode: code, same_as: null };
    c.count({ id: product.id, round: 0, elsewhere: {} }, "set", qty, product);
    sound.scan();
    toast("success", tf("اتضاف: {name}، {n}", { name: text, n: num(qty) }));
    setCurrent(product.id);
    // Products without a barcode come in a row; after a scanned one the next is scanned.
    setAdding(code ? null : { code: null });
  };
  const itIs = (known: Counted, qty: string) => {
    if (adding?.code) {
      const named: NewProduct = { id: newLocalId(), name: known.name, barcode: adding.code, same_as: known.id };
      c.count({ id: named.id, round: known.round }, "add", qty, named);
      sound.scan();
    }
    show(known.id);
  };
  const finish = async () => {
    if (c.waiting) await c.send();
    if (owner && !useQueue.getState().entries.some((e) => e.user_id === c.me && !e.refused)) {
      await sayDone(id).catch(() => undefined); // the review says who hasn't, if this didn't get through
      navigate(tenantTo(`/inventory/stocktakes/${id}`));
    } else setBox("finish");
  };
  const finished = async () => {
    try {
      await sayDone(id);
      toast("success", t("تمام. صاحب المحل هيراجع."));
      navigate(tenantTo("/inventory/stocktakes"));
    } catch (e) {
      toast("error", e instanceof ApiError ? e.message : String(e));
    }
  };

  const kept = early.waiting > 0 && <Alert>{tf("الباركودات اللي قريتها محفوظة، وهتتعدّ أول ما القايمة تفتح: {n}", { n: num(early.waiting) })}</Alert>;
  if (c.query.isError && !c.query.data) return <div className="grid gap-4">{kept}<Failed back="/inventory/stocktakes" title={t("الجرد ما فتحش")} message={(c.query.error as Error).message} onRetry={() => { void c.query.refetch(); void stocktake.refetch(); }} /></div>;
  if (!c.query.data || !s) return <div className="grid gap-4">{kept}<Waiting boxes={["h-12", "h-56", "h-64"]} /></div>;
  if (closed) return (
    <div className="grid gap-4">
      <Head back="/inventory/stocktakes" title={title(s)} />
      <Panel><p className={cn(PAD, "text-[15px]")}>{t("الجرد ده اتقفل. اللي اتعدّ بعد كده محفوظ في المحضر، بس مش محسوب.")}</p>
        <ul>{lateSums(late.filter((e) => e.stocktake_id === id && e.user_id === c.me)).map((l) => {
          const made = late.find((e) => e.product_id === l.product_id)?.product, of = c.find(l.product_id) ?? (made && blank(made));
          return of && (
            <li key={l.product_id} className="flex items-baseline justify-between gap-3 border-t border-line px-4 py-3 md:px-5">
              <span className="min-w-0 font-medium [overflow-wrap:anywhere]" lang={lang(name(of))}>{name(of)}</span>
              <span className="shrink-0 font-semibold">{l.more ? <Signed value={l.qty} /> : <Num>{l.qty}</Num>}{unit(of) && <> <bdi lang={lang(unit(of))}>{unit(of)}</bdi></>}</span>
            </li>
          );
        })}</ul>
      </Panel>
    </div>
  );

  const others = p ? Object.entries(p.counted).filter(([u, q]) => u !== c.me && Number(q)) : [];
  const person = (u: string) => s.people.find((x) => x.user_id === u)?.full_name ?? (u === c.me ? myName : "");
  const progress = planned ? tf("اتعدّ {n} من {of}", { n: num(counted.length), of: num(counted.length + left.length) }) : counted.length ? tf("اتعدّ {items}", { items: items(counted.length) }) : t("لسه محدش عدّ حاجة");
  const otherPhones = (s.phones ?? []).filter((x) => x.user_id === c.me && x.device_id !== phoneId() && x.device_id !== UNNAMED);
  const heldNow = c.held.reduce((n, o) => n + o.waiting, 0);
  const recorded = p && (p.recorded === null ? t("لسه ما اتجردش") : num(p.recorded));

  return (
    <div className={cn(PAGE, "md:max-w-6xl")}>
      <Head back="/inventory/stocktakes" title={all.length || s.scope !== "all" ? title(s) : t("أول جرد")} sub={progress}>
        {!reachable ? <Net off icon={<CloudOff className="size-4" aria-hidden />}>{c.waiting ? tf("{n} على الجهاز", { n: num(c.waiting) }) : t("مفيش نت")}</Net>
          : c.waiting ? <Net icon={<span className="size-2 animate-pulse rounded-full bg-current" aria-hidden />}>{t("بيتبعت")}</Net>
            : heldNow ? <Net off icon={<CloudOff className="size-4" aria-hidden />}>{tf("{n} على الجهاز", { n: num(heldNow) })}</Net>
            : <Net icon={<Check className="size-4" aria-hidden />}>{t("محفوظ")}</Net>}
      </Head>
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-4 lg:grid-cols-[440px_minmax(0,1fr)] lg:gap-6">
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          <form className="grid gap-1.5" onSubmit={(e) => { e.preventDefault(); const text = field.current?.value ?? ""; typed(text); if (field.current) field.current.value = ""; }}>
            <label htmlFor="st-scan" className="text-sm font-medium">{t("امسح أو اكتب الباركود أو الاسم")}</label>
            <span className="relative block">
              <ScanBarcode className="pointer-events-none absolute start-3.5 top-1/2 size-5 -translate-y-1/2 text-muted-foreground" aria-hidden />
              <Input id="st-scan" ref={field} autoComplete="off" enterKeyHint="search" className="h-[52px] border-2 border-primary ps-11 text-base" placeholder={t("جهاز الباركود بيكتب هنا لوحده")} />
            </span>
          </form>
          {!reachable && <Alert>{t("مفيش نت. كمّل عادي: كل اللي بتعدّه محفوظ على الجهاز ده وهيتبعت لوحده لما النت يرجع.")}</Alert>}
          {unsafe && <Alert>{t("المتصفح ده مش بيحفظ حاجة على الجهاز. خليك متوصل بالنت، وما تقفلش الصفحة قبل ما يبان «محفوظ».")}</Alert>}
          {reachable && error && c.waiting > 0 && <Alert>{tf("اللي عدّيته لسه على الجهاز وما اتبعتش: {why}", { why: error })}</Alert>}
          <HeldHere stocktake={id} />
          {otherPhones.length > 0 && <Alert>{tf("الحساب ده مفتوح على جهاز تاني في نفس الجرد: {phone}. اللي بيتعدّ على الاتنين بيتجمع، فما تعدّوش نفس المكان مرتين.", { phone: [...new Set(otherPhones.map((x) => phone(x.kind)))].join(t("، ")) })}</Alert>}
          {adding ? (
            <Adder key={adding.code ?? "bare"} code={adding.code} first={adding.name ?? ""} products={c.products} onAdd={add} onKnown={itIs} onScan={scan} onClose={() => setAdding(null)} />
          ) : !p ? (
            <div className="rounded-xl border border-dashed border-input bg-card px-5 py-9 text-center text-[15px] text-muted-foreground">
              {t(planned ? "امسح أول صنف، أو دوّر عليه بالاسم." : "امسح أول صنف. مفيش عليه باركود؟ اكتب اسمه.")}
            </div>
          ) : (
            <section className="rounded-xl border border-line bg-card p-4 text-center md:p-6">
              <h2 className="text-lg font-semibold leading-relaxed [overflow-wrap:anywhere]" lang={lang(name(p))}>{name(p)}</h2>
              <p className="text-[13px] text-muted-foreground">{[shelf(p.shelf_number), p.barcode || p.code || t("من غير باركود")].filter(Boolean).join(" · ")}</p>
              <div className="my-4 grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-3">
                <button type="button" className={STEP} aria-label={t("نقّص واحد")} disabled={Number(p.counted[c.me] ?? 0) < 1} onClick={() => c.count(p, "add", "-1")}><Minus className="size-6" aria-hidden /></button>
                <button type="button" className="rounded-xl py-1 hover:bg-background" onClick={() => setBox("type")}>
                  <b key={hit} aria-live="polite" className={cn("block font-bold leading-none tabular-nums motion-safe:animate-in motion-safe:zoom-in-90", sizeOf(num(total(p))))}><bdi dir="ltr">{num(total(p))}</bdi></b>
                  <span className="mt-2 block text-[13px] text-muted-foreground underline underline-offset-4">{unit(p) && <><bdi lang={lang(unit(p))}>{unit(p)}</bdi> · </>}{t("اكتب العدد")}</span>
                </button>
                <button type="button" className={STEP} aria-label={t("زوّد واحد")} onClick={() => plus(p)}><Plus className="size-6" aria-hidden /></button>
              </div>
              <div className="grid gap-2 text-[14px]">
                {p.round > 0 && !isCounted(p) && <p className="rounded-lg bg-background px-3 py-2">{t("بتعدّه من الأول. العد القديم اتلغى.")}</p>}
                {others.length > 0 && <p className="rounded-lg bg-background px-3 py-2">{tf("منهم {n} عدّ: {who}. لو نفس المكان، ما تتعدّش مرتين.", { n: num(others.reduce((n, [, q]) => n + Number(q), 0)), who: names(others.map(([u]) => person(u)).filter(Boolean)) })}</p>}
                {!p.planned && planned && s.scope !== "all" && <p className="text-muted-foreground">{t("مش من اللي بدأتوا تعدّوه. اتضاف للجرد ده.")}</p>}
                {c.query.data.shows_recorded && known && isCounted(p) && (s.show_recorded || peek ? <p className="text-muted-foreground">{t("على السيستم")}: {recorded}</p>
                  : <Button variant="ghost" className="mx-auto h-10 text-muted-foreground" onClick={() => setPeek(true)}><Eye className="size-4" aria-hidden />{t("وريني رقم السيستم")}</Button>)}
              </div>
            </section>
          )}
          <div className="hidden gap-2 lg:flex">{actions()}</div>
        </div>
        <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
          {c.refused.length > 0 && (
            <Panel tone="ask" title={t("ما اتحسبوش")} side={<Button variant="ghost" className="h-9" onClick={() => forgetRefused(id)}>{t("شيلهم من هنا")}</Button>}>
              <ul>{perProduct(c.refused).map((e) => (
                <li key={e.id} className="flex items-center gap-3 border-line px-4 py-3 text-sm [&+&]:border-t">
                  <div className="min-w-0 flex-1"><b className="font-semibold [overflow-wrap:anywhere]">{c.find(e.product_id)?.name ?? e.product?.name}</b> · <Num>{e.qty}</Num><p className="text-muted-foreground">{t(e.refused ?? "")}</p></div>
                  {c.find(e.product_id) && <Button variant="outline" className="h-9 shrink-0" onClick={() => show(e.product_id)}>{t("عِدّه تاني")}</Button>}
                </li>))}</ul>
            </Panel>
          )}
          <Panel title={t("آخر اللي اتعدّ")}>
            {counted.length === 0 ? <p className={cn(PAD, "text-[15px] text-muted-foreground")}>{t("لسه مفيش حاجة.")}</p> : (
              <ul>
                {counted.slice(0, 30).map((x) => (
                  <li key={x.id} className="border-line [&+&]:border-t">
                    <button type="button" onClick={() => show(x.id)} className={cn("flex min-h-14 w-full items-center gap-3 px-4 py-2 text-start hover:bg-background md:px-5", x.id === p?.id && "bg-background")}>
                      <span className="min-w-0 flex-1"><span className="line-clamp-2 font-medium [overflow-wrap:anywhere]" lang={lang(name(x))}>{name(x)}</span>
                        <span className="block truncate text-[13px] text-muted-foreground">
                          {[names(Object.keys(x.counted).map(person).filter(Boolean)), x.last_at && formatTime(x.last_at), x.waiting && t("لسه ما اتبعتش")].filter(Boolean).join(" · ")}
                        </span></span>
                      <span className="shrink-0 text-end"><b className="text-lg font-bold"><Num>{total(x)}</Num></b>{unit(x) && <small className="block text-[12px] text-muted-foreground" lang={lang(unit(x))}>{unit(x)}</small>}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
      <div className={cn(FOOT, "lg:hidden")}>{actions()}</div>

      {box === "type" && p && <Typed p={p} mine={p.counted[c.me]} onClose={() => setBox(null)} onSave={(qty) => { c.count(p, "set", qty); setHit((n) => n + 1); setBox(null); }} />}
      {box === "search" && (
        <Box tall title={t("دوّر على صنف")} onClose={() => setBox(null)} foot={<Button variant="outline" className={cn(TAP, "flex-1")} onClick={() => { setBox(null); setAdding({ code: null, name: query.trim() }); }}>{t("مش هنا؟ ضيفه صنف جديد")}</Button>}>
          <Input autoComplete="off" className={FIELD} aria-label={t("الاسم أو الباركود")} placeholder={t("الاسم أو الباركود")} value={query} onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && (byCode(c.products.values(), query) || looksLikeBarcode(query))) { e.preventDefault(); scan(query); setQuery(""); } }} />
          <Pick list={search(c.products.values(), query, 30)} empty={t("مفيش صنف بالاسم ده.")} onPick={show} />
        </Box>
      )}
      {box === "left" && (
        <Box tall title={left.length ? tf("لسه ما اتعدّش: {items}", { items: items(left.length) }) : t("الباقي")} onClose={() => setBox(null)}><Pick list={left} empty={t("كله اتعدّ.")} onPick={show} /></Box>
      )}
      {box === "finish" && (c.waiting ? (
        <Box title={t("استنى النت الأول")} onClose={() => setBox(null)} foot={<Button className={cn(TAP, "flex-1")} onClick={() => setBox(null)}>{t("ماشي")}</Button>}>
          <p>{tf("{n} من اللي عدّيته لسه على الجهاز ده. أول ما النت يرجع هيتبعت لوحده، وساعتها قول خلّصت.", { n: num(c.waiting) })}</p>
        </Box>
      ) : (
        <Box title={t("خلّصت عد؟")} onClose={() => setBox(null)} foot={<><Button className={cn(TAP, "flex-1")} onClick={finished}>{t("أيوه، خلّصت")}</Button><Button variant="ghost" className={TAP} onClick={() => setBox(null)}>{t("لسه")}</Button></>}>
          <p>{left.length ? tf("لسه ما اتعدّش: {items}. ينفع تكمّل في يوم تاني.", { items: items(left.length) }) : planned ? t("كله اتعدّ.") : tf("اتعدّ {items}", { items: items(counted.length) })}</p>
        </Box>
      ))}
    </div>
  );

  function actions() {
    return (
      <>
        {all.length > 0 && <Button variant="outline" className={TAP} onClick={() => { setQuery(""); setBox("search"); }}><Search className="size-[18px]" aria-hidden />{t("دوّر")}</Button>}
        {planned ? <Button variant="outline" className={TAP} onClick={() => setBox("left")}>{t("الباقي")} <Num className="font-semibold">{left.length}</Num></Button>
          : <Button variant="outline" className={TAP} onClick={() => setAdding({ code: null })}>{t("من غير باركود")}</Button>}
        <Button className={cn(TAP, "flex-1")} onClick={finish}>{t("خلّصت")}</Button>
      </>
    );
  }
}

const sizeOf = (n: string) => (n.length > 8 ? "text-4xl" : n.length > 5 ? "text-5xl" : "text-7xl");
const Net = ({ icon, off, children }: { icon: React.ReactNode; off?: boolean; children: React.ReactNode }) => (
  <span role="status" className={cn("flex shrink-0 items-center gap-1.5 text-[13px] font-medium", off ? "text-warning-ink" : "text-success-ink")}>{icon}{children}</span>
);
/** One line a product for what doesn't count, with what its entries came to. */
function perProduct(refused: Pending[]): Pending[] {
  const out = new Map<string, Pending>();
  for (const e of refused) {
    const had = out.get(e.product_id);
    out.set(e.product_id, had && e.op === "add" ? { ...had, qty: D(had.qty).plus(e.qty).toString(), refused: e.refused } : e);
  }
  return [...out.values()];
}

function Pick({ list, empty, onPick }: { list: Counted[]; empty: string; onPick: (id: string) => void }) {
  const { tf, name, shelf, lang } = useWords();
  if (!list.length) return <p className="py-6 text-muted-foreground">{empty}</p>;
  return (
    <ul className="-mx-5 mt-2">
      {list.slice(0, 200).map((p) => (
        <li key={p.id} className="border-line [&+&]:border-t">
          <button type="button" className="flex min-h-14 w-full items-center gap-3 px-5 py-2 text-start hover:bg-background" onClick={() => onPick(p.id)}>
            <span className="min-w-0 flex-1"><span className="block font-medium [overflow-wrap:anywhere]" lang={lang(name(p))}>{name(p)}</span>{p.shelf_number && <small className="text-[13px] text-muted-foreground">{shelf(p.shelf_number)}</small>}</span>
            {isCounted(p) && <small className="shrink-0 text-[13px] text-muted-foreground">{tf("اتعدّ {n}", { n: num(total(p)) })}</small>}
          </button>
        </li>
      ))}
    </ul>
  );
}

function Typed({ p, mine, onSave, onClose }: { p: Counted; mine: string | undefined; onSave: (qty: string) => void; onClose: () => void }) {
  const { t, name, unit } = useWords();
  const [text, setText] = useState(mine ? num(mine).replace(/,/g, "") : "");
  const [error, setError] = useState("");
  const twoWays = readsTwoWays(text, p.unit);
  const save = (e?: FormEvent) => {
    e?.preventDefault();
    const qty = readQuantity(text, p.unit);
    if (looksLikeBarcode(text)) { setText(""); return setError(t("ده باركود، مش عدد.")); }
    if (twoWays) return; // asked under the box
    if (!qty) return setError(t("اكتب عدد، زي 12 أو 2.5."));
    onSave(qty.toString());
  };
  return (
    <Box title={name(p)} onClose={onClose} foot={<Button className={cn(TAP, "flex-1")} onClick={() => save()}>{t("تمام")}</Button>}>
      <form onSubmit={save} noValidate>
        <label htmlFor="st-qty" className="mb-1.5 block font-medium">{t("كل اللي عدّيته منه")}{unit(p) && <> (<bdi>{unit(p)}</bdi>)</>}</label>
        <Input id="st-qty" dir="ltr" inputMode="decimal" autoComplete="off" className="h-[72px] text-center text-4xl font-bold tabular-nums md:text-4xl" value={text} onFocus={(e) => e.target.select()}
          onChange={(e) => { setText(e.target.value); setError(""); }} aria-invalid={!!error || twoWays || undefined} aria-describedby="st-qty-h" />
        {twoWays && <TwoReadings className="mt-2" typed={text} unit={p.unit ?? ""} onPick={setText} />}
        <p id="st-qty-h" role={error ? "alert" : undefined} className={cn("mt-2 text-[14px]", error ? "text-destructive-ink" : "text-muted-foreground")}>{error || t("الرقم ده بيحل محل اللي مسحته. ينفع كسور، زي 2.5.")}</p>
      </form>
    </Box>
  );
}

/** A product the system doesn't know: a name and a number, then the next. */
function Adder({ code, first, products, onAdd, onKnown, onScan, onClose }: {
  code: string | null; first: string; products: Map<string, Counted>; onAdd: (name: string, qty: string, code: string | null) => void;
  onKnown: (p: Counted, qty: string) => void; onScan: (code: string) => void; onClose: () => void;
}) {
  const { t, name, lang } = useWords();
  const [text, setText] = useState(first);
  const [qty, setQty] = useState("1");
  const [error, setError] = useState<{ at: "name" | "qty"; say: string } | null>(null);
  const nameField = useRef<HTMLInputElement>(null), qtyField = useRef<HTMLInputElement>(null);
  /** The product he has whose barcode this is, while «1,500» of it is asked about. */
  const [asked, setAsked] = useState<Counted | null>(null);
  const same = text.trim().length < 3 ? [] : search(products.values(), text, 2);
  const wrong = (at: "name" | "qty", say: string) => { setError({ at, say }); (at === "name" ? nameField : qtyField).current?.focus(); };
  /** The reader typed the next product into this field: count that one, once this one has its name. */
  const good = (): string | null => {
    if (!text.trim()) return wrong("name", t("اكتب اسم للصنف.")) ?? null;
    if (looksLikeBarcode(text)) return wrong("name", t("ده باركود، مش اسم.")) ?? null;
    if (looksLikeBarcode(qty)) return wrong("qty", t("ده باركود، مش عدد.")) ?? null;
    const n = parseNumber(qty);
    return n ? n.toString() : wrong("qty", t("اكتب عدد، زي 12 أو 2.5.")) ?? null;
  };
  const known = (p: Counted, typed = qty) => {
    if (!code) return onKnown(p, "1"); // only opens it: its number is typed there
    if (looksLikeBarcode(typed)) return wrong("qty", t("ده باركود، مش عدد."));
    if (readsTwoWays(typed, p.unit)) { setError(null); return setAsked(p); }
    const n = readQuantity(typed, p.unit);
    if (!n) return wrong("qty", t("اكتب عدد، زي 12 أو 2.5."));
    onKnown(p, n.toString());
  };
  const save = (e: FormEvent) => {
    e.preventDefault();
    const n = good();
    if (n === null) return;
    onAdd(text.trim(), n, code);
    setText(""); setQty("1"); setError(null);
    nameField.current?.focus();
  };
  return (
    <form onSubmit={save} noValidate className="rounded-xl border border-line bg-card p-4 md:p-5">
      <div className="mb-3 flex items-start gap-2">
        <div className="min-w-0 flex-1"><h2 className="text-base font-semibold">{t(code ? "صنف جديد" : "صنف من غير باركود")}</h2>{code && <p className="text-sm text-muted-foreground"><bdi dir="ltr" className="tabular-nums [overflow-wrap:anywhere]">{code}</bdi></p>}</div>
        <button type="button" onClick={onClose} aria-label={t("اقفل")} className="-me-2 -mt-1 grid size-10 place-items-center rounded-lg hover:bg-background"><X className="size-5" aria-hidden /></button>
      </div>
      <div className="grid grid-cols-[minmax(0,1fr)_96px] gap-3">
        <label className="grid gap-1.5 text-sm font-medium">{t("اسم الصنف")}
          <Input ref={nameField} autoFocus={!first} autoComplete="off" enterKeyHint="next" maxLength={256} className={FIELD} value={text} placeholder={t("زي: ماوس لاسلكي أسود")} aria-invalid={error?.at === "name" || undefined} aria-describedby="st-new-e"
            onChange={(e) => { setText(e.target.value); setError(null); }}
            onKeyDown={(e) => {
              if (e.key !== "Enter") return;
              e.preventDefault();
              if (looksLikeBarcode(text) && !code && !first) { onScan(text); return; }
              if (!text.trim()) wrong("name", t("اكتب اسم للصنف."));
              else if (looksLikeBarcode(text)) wrong("name", t("ده باركود، مش اسم."));
              else { qtyField.current?.focus(); qtyField.current?.select(); }
            }} />
        </label>
        <label className="grid gap-1.5 text-sm font-medium">{t("العدد")}
          <Input ref={qtyField} autoFocus={!!first} dir="ltr" inputMode="decimal" autoComplete="off" enterKeyHint="done" className={cn(FIELD, "text-center tabular-nums")} value={qty} onFocus={(e) => e.target.select()} aria-invalid={error?.at === "qty" || undefined} aria-describedby="st-new-e" onChange={(e) => { setQty(e.target.value); setError(null); setAsked(null); }} />
        </label>
      </div>
      <p id="st-new-e" role="alert" className="mt-1.5 text-[14px] text-destructive-ink empty:hidden">{error?.say}</p>
      {asked && <TwoReadings className="mt-1.5" typed={qty} unit={asked.unit ?? ""} onPick={(n) => known(asked, n)} />}
      {same.length > 0 && (
        <ul className="mt-2 overflow-hidden rounded-lg border border-line">{same.map((p) => (
          <li key={p.id} className="border-line [&+&]:border-t"><button type="button" className="flex min-h-12 w-full items-center gap-3 px-3 py-2 text-start text-sm hover:bg-background" onClick={() => known(p)}>
            <span className="min-w-0 flex-1 truncate">{t("عندك")}: <b className="font-semibold" lang={lang(name(p))}>{name(p)}</b></span><span className="shrink-0 font-medium text-primary">{t(code ? "ده باركوده" : "عِدّه")}</span></button></li>
        ))}</ul>
      )}
      <Button type="submit" className={cn(TAP, "mt-3 w-full")}>{t("ضيفه، واللي بعده")}</Button>
      <p className="mt-2.5 text-[13px] leading-relaxed text-muted-foreground">{t("السعر بعدين. لحد ما يتكتب، الصنف مش هيتباع على الكاشير.")}</p>
    </form>
  );
}
