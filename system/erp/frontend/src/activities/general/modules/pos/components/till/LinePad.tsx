import { Trash2 } from "lucide-react";
import { useState } from "react";

import { D, qty as fq } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { standsApart } from "@app/lib/unitWords";
import type { CartItem, Till } from "../../hooks/useTill";
import type { Discount } from "../../lib";
import { Keypad } from "../Keypad";
import { type Part, useEdit } from "./edit";
import { leftText } from "./left";
import { TILL_WORDS } from "../../tillStrings";

/** The chosen line's quantity, discount and price, with the keypad always at hand: what is typed is on the sale at
 * once. It holds no cursor, so a scan never lands in it. */
export function LinePad({ till, i }: { till: Till; i: CartItem | undefined }) {
  const words = useErpText(TILL_WORDS), { t, en } = words;
  const { was, read, parts } = useEdit(till, i ?? null);
  const [part, setPart] = useState<Part>("qty");
  const [kind, setKind] = useState<Discount["kind"]>(was?.kind ?? "percent");
  /** Typed so far, the line before it, and the value it has since: when that is another one (a scan, say), it is typed anew. */
  const [typed, setTyped] = useState<{ text: string; from: CartItem; then: string } | null>(null);
  const valueOf = (x: CartItem) => (part === "qty" ? x.qty : part === "off" ? x.discount?.value ?? "" : till.unitPrice(x).toString());
  const has = i ? valueOf(i) : "", text = typed && typed.then === has ? typed.text : null;

  const reading = (value: string, as = kind) => read(part, as, value.replace(/\.$/, ""));
  function write(value: string, as = kind) {
    if (!i || !/^\d*(\.\d{0,3})?$/.test(value)) return;
    const from = text === null ? i : typed!.from, r = reading(value, as);
    // What can't be kept changes nothing: 50 on its way to 500 isn't left on the line.
    if (r.why) till.setCart((c) => c.map((x) => (x.product.id === from.product.id ? { ...x, qty: from.qty, discount: from.discount, price: from.price } : x)));
    else r.keep();
    setTyped({ text: value, from, then: valueOf(r.why ? from : r.next!) });
  }
  const press = (key: string) => write(key ? (text ?? "") + key : (text ?? has).slice(0, -1));

  // «0.» is on its way to 0.5: nothing to say yet.
  const why = text && !/^0*\.?0*$/.test(text) ? reading(text).why : "";
  const left = i?.product.current_qty == null ? null : D(i.product.current_qty), over = part === "qty" && !!left && left.lt(i!.qty);
  const tabs = i ? parts : ([["qty", t("الكمية")]] as typeof parts);
  return (
    <div className="flex min-h-0 flex-col gap-2.5">
      <div role="tablist" inert={!i} className={`grid flex-none auto-cols-fr grid-flow-col gap-1 rounded-xl bg-secondary p-1 ${i ? "" : "opacity-40"}`}>
        {tabs.map(([p, name]) => <button key={p} type="button" role="tab" aria-selected={p === part} onClick={() => { setTyped(null); setPart(p); }} className="min-h-11 rounded-lg font-semibold text-foreground/70 aria-selected:bg-card aria-selected:text-foreground">{name}</button>)}
      </div>
      <div className={`flex h-15 flex-none items-center justify-center gap-3 rounded-xl border bg-card px-2 ${why ? "border-destructive" : "border-line"} ${i ? "" : "opacity-40"}`}>
        <output aria-label={tabs.find(([p]) => p === part)?.[1]} className="num min-w-12 border-b-3 border-primary bg-primary/8 px-2 text-center text-3xl leading-tight font-bold">{(text ?? (part === "qty" ? fq(has || 0) : has)) || "0"}</output>
        {part === "off" ? (
          <div role="radiogroup" aria-label={t("الخصم")} className="flex overflow-hidden rounded-lg border border-line">
            {(["percent", "amount"] as const).map((k) => <button key={k} type="button" role="radio" aria-checked={kind === k} onClick={() => { setKind(k); write(text ?? has, k); }} className="min-h-11 min-w-12 px-2.5 font-semibold aria-checked:bg-foreground aria-checked:text-background">{k === "percent" ? "%" : t("ج.م")}</button>)}
          </div>
        ) : <span className="text-muted-foreground">{part === "qty" ? i && <>{standsApart(i.product.unit) && "× "}<bdi>{unitName(i.product.unit, en, i.qty)}</bdi></> : t("ج.م")}</span>}
      </div>
      <p aria-live="polite" className={`line-clamp-2 min-h-5 flex-1 text-center text-sm leading-tight ${why || over ? "font-semibold text-destructive-ink" : "text-muted-foreground"}`}>
        {why || (part === "qty" && i && leftText(i.product, words))}
      </p>
      <Keypad onKey={press} off={!i} />
      <button type="button" disabled={!i} onClick={() => { sound.click(); till.setCart((c) => c.filter((x) => x.product.id !== i!.product.id)); }}
        className="flex min-h-13 flex-none items-center justify-center gap-2 rounded-xl border border-line bg-card font-semibold text-destructive-ink disabled:opacity-40"><Trash2 className="size-5" aria-hidden />{t("شيل الصنف المختار")}</button>
    </div>
  );
}
