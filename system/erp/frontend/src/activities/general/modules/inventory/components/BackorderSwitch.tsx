/**
 * «السماح بالبيع عند نفاد المخزون» — the per-product backorder flag.
 *
 * The value lives in the product's `extra` JSON under `allow_backorder`, the same
 * key the storefront stock guard reads before it refuses a quantity above the
 * balance (system/core/backend/.../storefront/stock.py). The form field itself is
 * declared by the inventory module's manifest, so the switch shows wherever the
 * workspace's product form places it.
 *
 * A switch that is off sends `false`, not nothing: turning the flag off has to
 * reach the server, and `cleanExtra` keeps booleans.
 */
import { Switch } from "@/components/kit/switch";

export const BACKORDER_KEY = "allow_backorder";

export function BackorderSwitch({ value, onChange, id }: {
  value: unknown; onChange: (v: boolean) => void; id: string;
}) {
  return (
    <div className="flex h-9 items-center">
      <Switch id={id} checked={value === true} onCheckedChange={(v: boolean) => onChange(v)} />
    </div>
  );
}
