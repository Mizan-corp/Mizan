import type Decimal from "decimal.js";
import { useEffect, useRef, useState } from "react";

import { Button, Input, Spinner } from "@/components/ui";
import { Kbd } from "@/components/kit/kbd";
import { qty as plainNumber } from "@/lib/format";
import { useHasKeys } from "@/lib/keyboard";
import { asCode } from "@app/lib/barcodeReader";
import { useErpText } from "@app/lib/erpStrings";
import { Amount } from "./Amount";
import { Keypad } from "./Keypad";
import "../payStrings";

export interface Buyer { name: string | null; national_id: string | null }

/** Who bought it, once a sale reaches what the tax authority asks it from (`from`, its own figure). It never holds the
 * sale: «هكمّلها بعدين» charges with nothing, and one of the two may be left empty. The number is kept nowhere but
 * in the sale: no autocomplete, and the reader doesn't take it for a barcode (`pattern`, lib/barcodeReader.ts). */
export function BuyerDetails({ from, total, name, id, onName, onId, onBack, onCharge, busy }: {
  from: string; total: Decimal; name: string; id: string; onName: (v: string) => void; onId: (v: string) => void;
  /** Not in a sheet of its own, which has its title and way back. */
  onBack?: () => void; onCharge: (buyer?: Buyer) => void; busy: boolean;
}) {
  const { t, tf } = useErpText();
  const keys = useHasKeys();
  const [told, setTold] = useState(false);
  const nameBox = useRef<HTMLInputElement>(null), idBox = useRef<HTMLInputElement>(null);
  useEffect(() => { (name ? idBox : nameBox).current?.focus(); }, []);

  const whole = /^[23]\d{13}$/.test(id);
  const wrong = !told && id.length <= 14 ? id && !/^[23]/.test(id) && t("الرقم القومي أوله 2 أو 3.")
    : id ? !whole && (id.length === 14 ? t("الرقم القومي أوله 2 أو 3.") : tf("الرقم القومي 14 رقم، والمكتوب {n}.", { n: id.length }))
      : !name.trim() && t("اكتب الاسم أو الرقم، أو اختار «هكمّلها بعدين».");
  const charge = () => {
    if (busy) return;
    // Pressing twice where «تم الدفع» was doesn't skip this.
    if (id ? !whole : !name.trim()) { setTold(true); (id || name ? idBox : nameBox).current?.focus(); return; }
    onCharge({ name: name.trim() || null, national_id: id || null });
  };
  const row = "flex items-center gap-3", label = "w-26 shrink-0 font-semibold", box = "h-12 min-w-0 flex-1 rounded-xl text-lg";
  return (
    <form noValidate className="flex min-h-0 min-w-0 flex-1 flex-col gap-2.5 bg-inherit text-base" autoComplete="off" onSubmit={(e) => { e.preventDefault(); charge(); }}
      onKeyDown={(e) => { if (e.key === "Escape" && onBack) { e.stopPropagation(); onBack(); } }}>
      <div>
        {onBack && <div className="flex items-center justify-between gap-3">
          <h3 className="text-lg font-bold">{t("بيانات المشتري")}</h3>
          <button type="button" disabled={busy} className="-me-2 min-h-11 px-2 font-semibold text-primary hover:underline" onClick={onBack}>{t("ارجع")}</button>
        </div>}
        <p className="leading-normal text-muted-foreground">{tf("المصلحة بتطلب اسم المشتري ورقمه القومي من {limit} ج.م وطالع.", { limit: plainNumber(from) })}</p>
      </div>
      <label className={row}><span className={label}>{t("الاسم زي البطاقة")}</span>
        <Input ref={nameBox} value={name} maxLength={100} autoComplete="off" spellCheck={false} className={box} onChange={(e) => onName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); idBox.current?.focus(); } }} /></label>
      <label className={row}><span className={label}>{t("الرقم القومي")}</span>
        <Input ref={idBox} value={id} dir="ltr" pattern="[23]\d{0,13}" inputMode={keys ? "numeric" : "none"} autoComplete="off" aria-invalid={!!wrong || undefined} aria-describedby="buyer-id-note"
          className={`num ${box} font-bold tracking-wide`} onChange={(e) => { setTold(false); onId(asCode(e.target.value).replace(/\D/g, "")); }} /></label>
      <p id="buyer-id-note" aria-live="polite" className={`min-h-6 text-sm ${wrong ? "font-semibold text-destructive-ink" : "text-muted-foreground"}`}>
        {wrong || (whole ? t("تمام، 14 رقم.") : id && tf("{n} من 14", { n: id.length }))}</p>
      {!keys && <Keypad to={idBox} />}
      <div className="sticky bottom-0 mt-auto flex flex-col gap-2 bg-inherit pt-1">
        <Button type="button" variant="outline" disabled={busy} className="h-12 text-base" onClick={() => onCharge()}>{t("هكمّلها بعدين")}</Button>
        <button type="submit" disabled={busy} className="flex min-h-15 items-center gap-3 rounded-xl bg-primary px-5 text-lg font-bold text-primary-foreground hover:bg-primary-hover disabled:bg-muted disabled:text-muted-foreground">
          {busy ? <span className="mx-auto"><Spinner /></span> : <><span>{t("سجّل البيعة")}</span><Amount v={total} className="ms-auto text-2xl" />{keys && <Kbd className="border-current/40 bg-transparent text-current">F2</Kbd>}</>}</button>
      </div>
    </form>
  );
}
