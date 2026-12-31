import { type ReactNode, useRef, useState } from "react";
import type Decimal from "decimal.js";
import { money, signedMoney } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { type Discount, discountOf, readDiscount, tooMuch } from "../lib";
import "../posStrings";
import { Under, wrong } from "./Under";

export const WHOLE_SALE = "sale";
export const discountControlId = (what: string) => `discount-${what}`;

/** A discount on a line or on the whole sale: a word to press, then a small field. Everything the till
 * shows of discounts is here; the rules are in lib.ts and, for good, on the server. */
export function DiscountControl({ what, name, of, value, max, onSet, onDone, onWhole, face, className, ok }: {
  /** The product's id, or WHOLE_SALE. */
  what: string;
  name: string;
  /** What it is taken off. */
  of: Decimal;
  value: Discount | null | undefined;
  /** The role's maximum, in percent. */
  max: string;
  onSet: (d: Discount | null) => void;
  onDone: () => void;
  /** «/» again in a line's field: to the whole sale's. */
  onWhole?: () => void;
  /** Another look than the word «خصم»: what is pressed, by what it takes off now, and its field a size larger. */
  face?: (off: Decimal) => ReactNode;
  className?: string;
  /** A button that takes it, where there may be no Enter in reach. */
  ok?: boolean;
}) {
  const { t, tf } = useErpText();
  const [draft, setDraft] = useState<{ text: string; kind: Discount["kind"] } | null>(null);
  const [issue, setIssue] = useState<string | null>(null);
  const closing = useRef(false);
  const field = `${discountControlId(what)}-field`;

  function type(next: { text: string; kind: Discount["kind"] } | null) {
    setDraft(next);
    setIssue(null);
  }
  function open() {
    closing.current = false;
    type({ text: value?.value ?? "", kind: value?.kind ?? "amount" });
  }
  function close(back = true) {
    closing.current = true;
    type(null);
    if (back) onDone();
  }
  function refuse(why: string): false {
    sound.error();
    setIssue(why);
    return false;
  }
  /** False when it can't be taken: it stays as it was typed, with why under it. */
  function keep(): boolean {
    const read = readDiscount(draft!.text, draft!.kind);
    if ("issue" in read) return refuse(t("اكتب خصمًا صحيحًا: مبلغ، أو نسبة حتى 100%"));
    const most = discountOf({ kind: "percent", value: max }, of);
    if (discountOf(read.discount, of).gt(most)) return refuse(tf("أقصى خصم ليك {max}%، يعني {most} هنا", { max, most: money(most) }));
    if (tooMuch(read.discount, of)) {
      return refuse(tf(what === WHOLE_SALE ? "الخصم أكبر من الفاتورة كلها: {most} ج.م" : "الخصم أكبر من تمن الصنف: {most} ج.م", { most: money(of) }));
    }
    onSet(read.discount);
    return true;
  }

  if (!draft) {
    const off = discountOf(value, of);
    return (
      <button
        type="button"
        id={discountControlId(what)}
        aria-label={tf("خصم على {name}", { name })}
        onClick={(e) => { e.stopPropagation(); open(); }}
        className={className ?? "rounded px-1 font-sans underline decoration-dotted underline-offset-2 hover:text-foreground pointer-coarse:min-h-11"}
      >
        {face ? face(off) : off.gt(0) ? `${t("خصم")} ${signedMoney("−", off)}${value?.kind === "percent" ? ` (${value.value}%)` : ""}` : t("خصم")}
      </button>
    );
  }
  return (
    <span
      data-discount-open
      className="inline-flex flex-wrap items-center gap-1"
      onClick={(e) => e.stopPropagation()}
      onBlur={(e) => {
        if (closing.current || e.currentTarget.contains(e.relatedTarget)) return;
        if (keep()) close(false);
      }}
    >
      <input
        autoFocus
        {...wrong(field, issue)}
        data-cart-number="true"
        inputMode="decimal"
        autoComplete="off"
        aria-label={tf("خصم على {name}", { name })}
        value={draft.text}
        className={`num rounded border-primary bg-background text-center font-bold text-foreground outline-none aria-invalid:border-destructive pointer-coarse:h-11 ${face ? "h-10 w-16 border-2 text-base" : "h-7 w-16 border text-xs"}`}
        onFocus={(e) => e.target.select()}
        onChange={(e) => type({ kind: /[%٪]/.test(e.target.value) ? "percent" : draft.kind, text: e.target.value.replace(/[%٪]/g, "") })}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            if (keep()) close();
            else e.currentTarget.select();
          } else if (e.key === "Escape") {
            e.stopPropagation();
            close();
          } else if (e.key === "/" && onWhole) {
            e.preventDefault();
            close(false);
            onWhole();
          }
        }}
      />
      {(["percent", "amount"] as const).map((kind) => (
        <button
          key={kind}
          type="button"
          data-discount-kind
          aria-pressed={draft.kind === kind}
          onClick={(e) => { type({ ...draft, kind }); (e.currentTarget.parentElement?.querySelector("input"))?.focus(); }}
          className={`rounded border px-1 font-bold pointer-coarse:size-11 ${face ? "h-10 min-w-9 text-sm" : "h-7 min-w-7 text-[11px]"} ${draft.kind === kind ? "border-primary bg-primary/10 text-primary" : "border-line text-muted-foreground"}`}
        >
          {kind === "percent" ? "%" : t("ج.م")}
        </button>
      ))}
      {ok && <button type="button" onClick={() => { if (keep()) close(); }} className="h-10 rounded bg-primary px-3.5 text-sm font-bold text-primary-foreground pointer-coarse:h-11">{t("تمام")}</button>}
      <Under of={field} text={issue} className="basis-full whitespace-normal font-sans" />
    </span>
  );
}
