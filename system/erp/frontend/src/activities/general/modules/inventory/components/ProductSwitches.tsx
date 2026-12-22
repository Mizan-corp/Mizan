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
