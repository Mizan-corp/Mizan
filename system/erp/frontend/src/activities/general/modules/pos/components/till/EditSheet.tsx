import { Minus, Plus, Trash2 } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { useHasKeys } from "@/lib/keyboard";
import { D, money } from "@/lib/format";
import { sound } from "@/lib/sound";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import type { CartItem, Till } from "../../hooks/useTill";
import { type Discount, listedPrice, priceChanged, stepQty } from "../../lib";
import { Amount } from "../Amount";
import { WHOLE_SALE } from "../DiscountControl";
import { Keypad } from "../Keypad";
import { type Part, useEdit } from "./edit";
import { leftText } from "./left";
import { TillSheet } from "./TillSheet";
import { TILL_WORDS } from "../../tillStrings";

const PERCENTS = ["5", "10", "15", "20"];
const step = "grid size-14 shrink-0 place-items-center rounded-xl border border-line text-primary active:bg-secondary";

/** One line of the sale, or the discount on all of it, changed with the thumb: a phone's rows are too narrow for it.
 * `what`: the product's id, or WHOLE_SALE. */
export function EditSheet({ till, what, onClose }: { till: Till; what: string | null; onClose: () => void }) {
  const { t } = useErpText(TILL_WORDS);
  const i = till.cart.find((x) => x.product.id === what) ?? null;
  if (!i && what !== WHOLE_SALE) return null;
  return <Editor key={what} till={till} i={i} onClose={onClose} title={i ? <bdi>{i.product.name}</bdi> : t("خصم على الفاتورة")} />;
}

function Editor({ till, i, title, onClose }: { till: Till; i: CartItem | null; title: ReactNode; onClose: () => void }) {
  const words = useErpText(TILL_WORDS), { t, tf, en } = words;
  const keys = useHasKeys();
  const { setCart, mode, override, setSaleDiscount } = till;
  const { was, start, read, parts: tabs } = useEdit(till, i);
  const [part, setPart] = useState<Part>(i ? "qty" : "off");
  const [kind, setKind] = useState<Discount["kind"]>(was?.kind ?? "percent");
  const [issue, setIssue] = useState("");
  /** Typed so far, and what the sale had then: when that changes under it (a scan), what is typed no longer counts. */
  const [typed, setTyped] = useState<{ text: string; over: string } | null>(null);
  const has = start(part), edited = typed?.over === has, text = edited ? typed.text : has;
  const said = edited ? issue : "";
  const setText = (v: string) => setTyped({ text: v, over: has });
  const box = useRef<HTMLInputElement>(null);
  useEffect(() => { requestAnimationFrame(() => { box.current?.focus(); box.current?.select(); }); }, [part, has]);

  // The line, or the sale's discount, as typed so far.
  const { next, of, less, why, asks, keep: set } = read(part, kind, text);
  const left = i?.product.current_qty == null ? null : D(i.product.current_qty), over = part === "qty" && !why && !!left && left.lt(next!.qty);

  /** False, and why, when what is typed can't be kept. */
  function keep(): boolean {
    if (!edited) return true;
    if (why) { sound.error(); setIssue(why); box.current?.select(); return false; }
    set();
    return true;
  }
  function go(to: Part) {
    if (to === part || !keep()) return;
    setIssue(""); setTyped(null); setPart(to);
  }
  const type = (v: string) => {
    setIssue("");
    if (part === "off" && /[%٪]/.test(v)) setKind("percent");
    setText(part === "off" ? v.replace(/[%٪]/g, "") : v);
  };
  // Only what can be kept, with everything already taken off the sale.
  const ready = part === "off" ? PERCENTS.filter((p) => !read("off", "percent", p).why) : [];
  const by = (way: 1 | -1) => { setIssue(""); if (!why) setText(stepQty(next!.qty, way)); };

  return (
    <TillSheet open title={title} onClose={() => { keep(); onClose(); }} foot={(<>
      {(i || was) && <button type="button" className="flex min-h-15 items-center gap-2 rounded-xl border border-line px-4 font-semibold text-destructive-ink"
        onClick={() => { sound.click(); if (i) setCart((c) => c.filter((x) => x.product.id !== i.product.id)); else setSaleDiscount(null); onClose(); }}>
        <Trash2 className="size-5" aria-hidden />{t(i ? "شيله" : "شيل الخصم")}</button>}
      <button type="button" className="flex min-h-15 flex-1 items-center justify-between gap-3 rounded-xl bg-primary px-5 text-lg font-bold text-primary-foreground" onClick={() => { if (keep()) onClose(); }}>
        <span>{t("تمام")}</span><Amount v={of.minus(less)} className="text-xl" /></button>
    </>)}>
      <div className="flex flex-col gap-3 pb-1">
        {tabs.length > 1 && (
          <div role="tablist" className="grid auto-cols-fr grid-flow-col gap-1 rounded-xl bg-secondary p-1">
            {tabs.map(([p, name]) => <button key={p} type="button" role="tab" aria-selected={p === part} onClick={() => go(p)} className="min-h-11 rounded-lg font-semibold text-foreground/70 aria-selected:bg-card aria-selected:text-foreground">{name}</button>)}
          </div>
        )}
        <div className="flex items-center justify-center gap-3">
          {part === "qty" && <button type="button" className={`${step} me-auto`} aria-label={t("نقّص")} onClick={() => by(-1)}><Minus className="size-6" aria-hidden /></button>}
          <input ref={box} data-cart-number="typed" inputMode={keys ? "decimal" : "none"} autoComplete="off" dir="ltr" value={text} onChange={(e) => type(e.target.value)}
            aria-label={part === "qty" ? t("الكمية") : part === "off" ? t("الخصم") : t("السعر")} aria-invalid={!!said || undefined} onFocus={(e) => e.target.select()}
            onKeyDown={(e) => {
              if (e.key === "Enter") { e.preventDefault(); if (keep()) onClose(); }
              // Undone first; a second time closes. A scan here undoes what it wrote the same way.
              if (e.key === "Escape" && text !== has) { e.preventDefault(); e.stopPropagation(); setIssue(""); setTyped(null); }
            }}
            className="num h-18 w-40 border-b-4 border-primary bg-primary/8 text-center text-5xl font-bold outline-none aria-invalid:border-destructive" />
          {part === "qty" && <button type="button" className={`${step} ms-auto`} aria-label={t("زوّد")} onClick={() => by(1)}><Plus className="size-6" aria-hidden /></button>}
          {part === "off" && (
            <div role="radiogroup" aria-label={t("الخصم")} className="flex overflow-hidden rounded-lg border border-line">
              {(["percent", "amount"] as const).map((k) => <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => { setIssue(""); setKind(k); setText(text); }} className="min-h-12 min-w-14 px-3 font-semibold aria-checked:bg-foreground aria-checked:text-background">{k === "percent" ? "%" : t("ج.م")}</button>)}
            </div>
          )}
        </div>
        {ready.length > 0 && (
          <div className="grid auto-cols-fr grid-flow-col gap-2">
            {ready.map((p) => (
              <button key={p} type="button" aria-pressed={kind === "percent" && text === p} onClick={() => { setIssue(""); setKind("percent"); setText(p); }}
                className="num min-h-12 rounded-xl border border-line font-semibold aria-pressed:border-primary aria-pressed:bg-primary/8 aria-pressed:text-primary aria-pressed:ring-1 aria-pressed:ring-primary">{p}%</button>
            ))}
          </div>
        )}
        {said && asks ? (
          <TwoReadings typed={text} unit={unitName(i!.product.unit, en)} className="justify-center" onPick={(v) => { setIssue(""); setText(v); }} />
        ) : (
          <p aria-live="polite" className={`min-h-6 text-center ${said || over ? "font-semibold text-destructive-ink" : "text-muted-foreground"}`}>
            {said || (part === "qty" ? leftText(i!.product, words)
              : part === "off" ? tf("كان {was}، والخصم {off}", { was: money(of), off: money(less) })
                : priceChanged(next!, mode, override) && tf(i!.product.price_from ? "بتبدأ من {price}" : "سعر معدّل، الأصلي {price}", { price: money(listedPrice(i!.product, mode)) }))}
          </p>
        )}
        {!keys && <Keypad to={box} />}
      </div>
    </TillSheet>
  );
}
