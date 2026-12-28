import { useRef, useState } from "react";
import type Decimal from "decimal.js";
import { useToast } from "@/components/ui";
import { money } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { type Discount, discountOf, readDiscount } from "../lib";
import "../posStrings";

export const WHOLE_SALE = "sale";
export const discountControlId = (what: string) => `discount-${what}`;

/** A discount on a line or on the whole sale: a word to press, then a small field. Everything the till
 * shows of discounts is here; the rules are in lib.ts and, for good, on the server. */
export function DiscountControl({ what, name, of, value, max, onSet, onDone, onWhole }: {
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
}) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const [draft, setDraft] = useState<{ text: string; kind: Discount["kind"] } | null>(null);
  const closing = useRef(false);

  function open() {
    closing.current = false;
    setDraft({ text: value?.value ?? "", kind: value?.kind ?? "amount" });
  }
  function close(back = true) {
    closing.current = true;
    setDraft(null);
    if (back) onDone();
  }
  function keep(): boolean {
    const read = readDiscount(draft!.text, draft!.kind);
    if ("issue" in read) {
      sound.error();
      toast("warning", t("اكتب خصمًا صحيحًا: مبلغ، أو نسبة حتى 100%"));
      return false;
    }
    const most = discountOf({ kind: "percent", value: max }, of);
    if (discountOf(read.discount, of).gt(most)) {
      sound.error();
      toast("warning", tf("أقصى خصم لدورك {max}%: {most} هنا", { max, most: money(most) }));
      return false;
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
        className="rounded px-1 font-sans underline decoration-dotted underline-offset-2 hover:text-foreground pointer-coarse:min-h-11"
      >
        {off.gt(0) ? `${t("خصم")} −${money(off)}${value?.kind === "percent" ? ` (${value.value}%)` : ""}` : t("خصم")}
      </button>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1"
      onClick={(e) => e.stopPropagation()}
      onBlur={(e) => {
        if (closing.current || e.currentTarget.contains(e.relatedTarget)) return;
        keep();
        close(false);
      }}
    >
      <input
        autoFocus
        data-cart-number="true"
        inputMode="decimal"
        autoComplete="off"
        aria-label={tf("خصم على {name}", { name })}
        value={draft.text}
        className="num h-7 w-16 rounded border border-primary bg-background text-center text-xs font-bold text-foreground outline-none pointer-coarse:h-11"
        onFocus={(e) => e.target.select()}
        onChange={(e) => setDraft({ kind: /[%٪]/.test(e.target.value) ? "percent" : draft.kind, text: e.target.value.replace(/[%٪]/g, "") })}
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
          onClick={(e) => { setDraft({ ...draft, kind }); (e.currentTarget.parentElement?.querySelector("input"))?.focus(); }}
          className={`h-7 min-w-7 rounded border px-1 text-[11px] font-bold pointer-coarse:size-11 ${draft.kind === kind ? "border-primary bg-primary/10 text-primary" : "border-line text-muted-foreground"}`}
        >
          {kind === "percent" ? "%" : t("ج.م")}
        </button>
      ))}
    </span>
  );
}
