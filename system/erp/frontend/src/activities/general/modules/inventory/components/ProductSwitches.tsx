/**
 * What a product is to the stock, on its form: goods or a service (`kind`), a product the owner won't
 * count (`never_count`), and one that may be sold past zero (`allow_backorder`, read by the storefront's
 * stock guard). A new product can also be given its first count here.
 *
 * All are columns, not `extra` keys: an extra key only exists where an activity variant or the workspace
 * declares that field. A switch that is off sends `false`, not nothing: turning it off has to reach the
 * server.
 */
import { latinDigits } from "@/lib/format";
import { Switch } from "@/components/kit/switch";
import type { Locale } from "@/i18n";
import { TwoReadings } from "@app/components/TwoReadings";
import { erpFormat, erpText, useErpText } from "@app/lib/erpStrings";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { Input, Select } from "@/components/ui";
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

export type ProductKind = "stocked" | "service";

/** Goods on a shelf, or a service (installing, repairing), which has no stock at all. */
export function KindSelect({ id, value, disabled, onChange }: { id: string; value: ProductKind; disabled?: boolean; onChange: (v: ProductKind) => void }) {
  const { t } = useErpText();
  return (
    <div className="flex flex-col gap-1">
      <Select id={id} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value as ProductKind)}>
        <option value="stocked">{t("منتج له مخزون")}</option>
        <option value="service">{t("خدمة، زي التركيب أو الصيانة")}</option>
      </Select>
      {value === "service" && <p className="text-xs text-muted-foreground">{t("الخدمة بتتباع من غير مخزون ولا جرد.")}</p>}
    </div>
  );
}

/** The owner won't count this product: it sells freely and no list asks for its count. */
export function NeverCountSwitch({ value, onChange, id }: {
  value: unknown; onChange: (v: boolean) => void; id: string;
}) {
  const { t } = useErpText();
  return (
    <div className="flex flex-col gap-1">
      <SettingSwitch id={id} checked={value === true} onChange={onChange} />
      <p className="text-xs text-muted-foreground">{t("لحاجة ما بتتعدّش زي المسامير: بتتباع عادي ومن غير رصيد.")}</p>
    </div>
  );
}

/** A new product's first count. Empty is not zero: the product sells, and its count is asked for later. */
export function OpeningQtyField({ id, qty, unit, warehouseId, warehouses, onChange }: {
  id: string; qty: string; unit: string; warehouseId: string; warehouses: { id: string; name: string }[]; onChange: (qty: string, warehouseId: string) => void;
}) {
  const { t, lang } = useErpText();
  const twoWays = readsTwoWays(qty, unit);
  const wrong = !!qty.trim() && readQuantity(qty, unit) === null;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-2">
        <Input id={id} className="num min-w-0 flex-1" inputMode="decimal" value={qty} aria-invalid={wrong || undefined}
               onChange={(e) => onChange(e.target.value, warehouseId)} />
        {warehouses.length > 1 && (
          <Select className="w-1/2" value={warehouseId} aria-label={t("في أنهي فرع")} onChange={(e) => onChange(qty, e.target.value)}>
            {warehouses.map((w) => <option key={w.id} value={w.id} lang={lang(w.name)}>{w.name}</option>)}
          </Select>
        )}
      </div>
      {twoWays ? <TwoReadings typed={qty} unit={unit} onPick={(q) => onChange(q, warehouseId)} />
        : wrong ? <p className="text-xs text-destructive" role="alert">{t("اكتب رقم، أو سيبها فاضية.")}</p>
        : <p className="text-xs text-muted-foreground">{t("مش عارف العدد؟ سيبها فاضية وعدّه بعدين.")}</p>}
    </div>
  );
}

/** How few of it, in all branches together, needs a new order. Empty: no point, so it is only told of once it runs out. */
export function ReorderPointField({ id, value, unit, onChange }: { id: string; value: string; unit: string; onChange: (v: string) => void }) {
  const { t } = useErpText();
  const wrong = !!value.trim() && readQuantity(value, unit) === null;
  return (
    <div className="flex flex-col gap-1">
      <Input id={id} className="num" inputMode="decimal" value={value} aria-invalid={wrong || undefined} onChange={(e) => onChange(e.target.value)} />
      {readsTwoWays(value, unit) ? <TwoReadings typed={value} unit={unit} onPick={onChange} />
        : wrong ? <p className="text-xs text-destructive" role="alert">{t("اكتب رقم، أو سيبها فاضية.")}</p>
        : <p className="text-xs text-muted-foreground">{t("ننبّهك لما اللي في كل الفروع يوصل للعدد ده. فاضية: ننبّهك لما يخلص بس.")}</p>}
    </div>
  );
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
const ascii = (v: string) => latinDigits(v).trim();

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
