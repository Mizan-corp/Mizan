// «كمّل دول»: counted products that lack a price or a cost. Each field is saved as it is left; a row
// stays where it is until the page is opened again, so nothing moves under his finger.
import { type KeyboardEvent, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Check, CheckCircle2 } from "lucide-react";
import { Input } from "@/components/kit/input";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useBranch } from "@app/components/AppShell";
import { parseNumber } from "../lib";
import { STOCK_KEYS } from "../api";
import { plainError } from "@app/lib/plainError";
import { type Unfinished, useUnfinished } from "./api";
import { Failed, Head, Notice, Panel, ROW, Waiting } from "./parts";
import { HOME } from "./StocktakesPage";
import { looksLikeBarcode } from "./tally";
import { num, useWords } from "./words";

type Field = "retail_price" | "cost_price";

export default function UnfinishedPage() {
  const { t, tf, items } = useWords();
  const [query] = useSearchParams();
  const { branchId } = useBranch();
  const list = useUnfinished(branchId);
  const [first, setFirst] = useState<Unfinished[] | null>(null);
  const [saved, setSaved] = useState<Record<string, Partial<Record<Field, string>>>>({});
  if (list.data && !first) setFirst([...list.data].sort((a, b) => Number(Number(a.retail_price) > 0) - Number(Number(b.retail_price) > 0)));
  const from = query.get("from");
  const back = from ? `${HOME}/${from}` : HOME;
  if (list.isError && !first) return <Failed back={HOME} title={t("الجرد ما فتحش")} message={plainError(list.error)} onRetry={() => list.refetch()} />;
  if (!first) return <Waiting boxes={["h-12", "h-96"]} />;
  const has = (p: Unfinished, field: Field) => Number(saved[p.product_id]?.[field] ?? (field === "retail_price" ? p.retail_price : p.cost)) > 0;
  const left = first.filter((p) => !has(p, "retail_price") || !has(p, "cost_price")).length, noPrice = first.filter((p) => !has(p, "retail_price")).length;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4 md:mx-auto md:max-w-3xl">
      <Head back={back} title={t("كمّل دول")} sub={left ? tf("باقي {items}", { items: items(left) }) : t("كله كمل")} />
      {!first.length ? <Notice icon={<CheckCircle2 className="size-8" aria-hidden />} title={t("كله كامل")} text={t("كل اللي اتعدّ ليه سعر وتكلفة.")} /> : <>
        <p role="status" className="text-[15px] leading-relaxed text-muted-foreground md:text-sm">{noPrice ? tf("من غير سعر: {items}. مفيش بيع على الكاشير لحد ما تكتبه.", { items: items(noPrice) }) : left ? t("كل صنف ليه سعر. الناقص تكلفة بس.") : t("كله كامل")} {t("بيتحفظ وانت بتكتب.")}</p>
        <Panel><ul>{first.map((p) => <Row key={p.product_id} p={p} onSaved={(field, value) => setSaved((s) => ({ ...s, [p.product_id]: { ...s[p.product_id], [field]: value } }))} />)}</ul></Panel>
      </>}
    </div>
  );
}

function Row({ p, onSaved }: { p: Unfinished; onSaved: (field: Field, value: string) => void }) {
  const { t, tf, name, unit, lang } = useWords();
  return (
    <li className={cn(ROW, "grid gap-3 px-4 py-3.5 md:grid-cols-[minmax(0,1fr)_150px_150px] md:items-start md:px-5")}>
      <div className="min-w-0 md:pt-6"><b className="block font-semibold [overflow-wrap:anywhere]" lang={lang(name(p))}>{name(p)}</b><small className="text-[13px] text-muted-foreground">{p.qty !== null && <>{tf("العدد {n}", { n: num(p.qty) })} <bdi>{unit(p)}</bdi></>}</small></div>
      <div className="grid grid-cols-2 gap-3 md:contents">
        <Price p={p} field="retail_price" label={t("سعر البيع")} start={p.retail_price} onSaved={onSaved} /><Price p={p} field="cost_price" label={t("التكلفة")} start={p.cost} onSaved={onSaved} />
      </div>
    </li>
  );
}

function Price({ p, field, label, start, onSaved }: { p: Unfinished; field: Field; label: string; start: string; onSaved: (field: Field, value: string) => void }) {
  const { t, name } = useWords();
  const client = useQueryClient();
  const [text, setText] = useState(Number(start) > 0 ? num(start).replace(/,/g, "") : "");
  const [state, setState] = useState<{ saved?: boolean; error?: string }>({});
  const last = useRef(text);
  const save = async () => {
    if (text.trim() === last.current) return;
    const value = parseNumber(text, 2);
    if (looksLikeBarcode(text)) return setState({ error: t("ده باركود، مش عدد.") });
    if (!value) return setState({ error: t("اكتب رقم، زي 120 أو 99.5.") });
    try {
      await api.put(`/products/${p.product_id}`, { [field]: value.toString() });
      last.current = text.trim();
      setState({ saved: true });
      onSaved(field, value.toString());
      // The other screens read it again when they are opened; this list stays as it is.
      for (const key of ["stocktakes", ...STOCK_KEYS]) void client.invalidateQueries({ queryKey: [key], refetchType: "none" });
    } catch (e) {
      setState({ error: plainError(e) });
    }
  };
  const enter = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    const all = [...document.querySelectorAll<HTMLInputElement>("input[data-price]")];
    const next = all[all.indexOf(e.currentTarget) + 1];
    if (next) next.focus(); else e.currentTarget.blur();
  };
  const id = `${field}-${p.product_id}`;
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="flex items-center gap-1.5 text-[13px] text-muted-foreground">{label}{state.saved && <Check className="size-3.5 text-success-ink" aria-label={t("محفوظ")} />}</label>
      <Input id={id} data-price dir="ltr" inputMode="decimal" autoComplete="off" className="h-12 text-base tabular-nums md:h-10 md:text-sm" value={text} aria-label={`${label}: ${name(p)}`} aria-invalid={!!state.error || undefined} aria-describedby={`${id}-e`}
        onFocus={(e) => e.target.select()} onChange={(e) => { setText(e.target.value); setState({}); }} onBlur={save} onKeyDown={enter} />
      <p id={`${id}-e`} role="alert" className="text-[13px] text-destructive-ink empty:hidden">{state.error}</p>
    </div>
  );
}
