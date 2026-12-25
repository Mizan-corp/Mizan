/**
 * The two per-product switches the storefront's stock rules depend on.
 *
 * «يتتبع المخزون» is the product's own `stock_status` column: a tracked product is
 * counted, and the storefront refuses a quantity above its balance. «السماح بالبيع
 * عند نفاد المخزون» is the product's `allow_backorder` column, which the stock
 * guard reads (system/core/backend/.../storefront/stock.py). Neither was reachable
 * from the product form before, which meant a merchant could not turn the guard on
 * or off.
 *
 * Both are columns, not `extra` keys: an extra key only exists where an activity
 * variant or the workspace declares that field, so a shop whose activity declares
 * none could not save the setting at all (the save was refused as an unknown
 * field). A column is there for every shop. A switch that is off sends `false`,
 * not nothing: turning a flag off has to reach the server.
 */
import { Switch } from "@/components/kit/switch";
import type { Locale } from "@/i18n";
import { erpFormat, erpText, useErpText } from "@app/lib/erpStrings";
import "../inventoryStrings";

function SettingSwitch({ checked, onChange, id }: {
  checked: boolean; onChange: (v: boolean) => void; id: string;
}) {
  return (
    <div className="flex h-9 items-center">
      <Switch id={id} checked={checked} onCheckedChange={(v: boolean) => onChange(v)} />
    </div>
  );
}

/** Stock is counted for this product (the guard only applies to tracked products). */
export function TrackingSwitch({ tracked, onChange, id }: {
  tracked: unknown; onChange: (v: boolean) => void; id: string;
}) {
  return <SettingSwitch id={id} checked={tracked === "tracked"} onChange={onChange} />;
}

/** The product may be sold past zero on purpose. */
export function BackorderSwitch({ value, onChange, id }: {
  value: unknown; onChange: (v: boolean) => void; id: string;
}) {
  return <SettingSwitch id={id} checked={value === true} onChange={onChange} />;
}

const DAYS = /^\d{1,2}$/;
export const LEAD_DAYS_MAX = 90;
/** «٣» typed on an Arabic keyboard reads as 3. */
const ascii = (v: string) => v.trim().replace(/[\u0660-\u0669]/g, (d) => String(d.charCodeAt(0) - 0x0660));

/** What is wrong with a typed preparation time, or null. Both empty is fine (not said). */
export function leadDaysProblem(lo: string, hi: string, locale: Locale = "ar"): string | null {
  const a = ascii(lo), b = ascii(hi);
  if ((a && (!DAYS.test(a) || Number(a) > LEAD_DAYS_MAX)) || (b && (!DAYS.test(b) || Number(b) > LEAD_DAYS_MAX))) {
    return erpFormat(locale, "مدة التجهيز عدد أيام من 0 لـ {max}، أو سيبها فاضية.", { max: LEAD_DAYS_MAX });
  }
  if (a && b && Number(b) < Number(a)) return erpText(locale, "«من» لازم تكون أقل من «إلى» أو زيها.");
  return null;
}

/** The preparation time as the products API takes it: one number alone is that many days; both
    empty clears it on an edit (`clear_lead_days`) and sends nothing on a new product. */
export function leadDaysBody(lo: string, hi: string, editing: boolean): Record<string, unknown> {
  const a = ascii(lo), b = ascii(hi);
  if (!a && !b) return editing ? { clear_lead_days: true } : {};
  return { lead_days_min: Number(a || b), lead_days_max: Number(b || a) };
}

/** «مدة التجهيز لو مش متوفر»: how many days the product takes to get ready when it is sold without
    stock. The site adds it to the delivery days; empty, it promises no day for it (sf3 trial). */
export function LeadDaysField({ id, min, max, onChange }: {
  id: string; min: string; max: string; onChange: (min: string, max: string) => void;
}) {
  const { locale, t, en } = useErpText();
  const problem = leadDaysProblem(min, max, locale);
  const box = "num h-9 w-16 rounded-md border border-input bg-background px-2 text-sm";
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2 text-sm">
        <input id={id} className={box} inputMode="numeric" dir="ltr" maxLength={2} placeholder="2" value={min}
               aria-invalid={problem ? true : undefined} onChange={(e) => onChange(e.target.value, max)} />
        <span>{en ? "to" : "لـ"}</span>
        <input className={box} inputMode="numeric" dir="ltr" maxLength={2} placeholder="4" value={max} aria-label={t("مدة التجهيز: إلى")}
               aria-invalid={problem ? true : undefined} onChange={(e) => onChange(min, e.target.value)} />
        <span>{t("أيام")}</span>
      </div>
      <p className="text-xs text-muted-foreground">
        {t("لو اتباع وهو مش في المخزن، الموقع بيضيف المدة دي على أيام التوصيل. فاضية: الموقع ما بيوعدش بميعاد، وبيقول إن الميعاد بيتأكد في التليفون.")}
      </p>
      {problem && <p className="text-xs text-destructive" role="alert">{problem}</p>}
    </div>
  );
}
