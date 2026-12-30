// After a stocktake is approved: the medicines a count left with no expiry date, and where to write them.
import { needsBatches, useWorkspaceProfile } from "@app/lib/workspace";
import { GoTo, PAD, Panel } from "@activities/general/modules/inventory/stocktake/parts";
import { useUndated } from "../api";
import { useAmounts } from "../strings";

export function UndatedPanel({ warehouseId }: { warehouseId: string }) {
  const { t, tf, items } = useAmounts();
  const kept = needsBatches(useWorkspaceProfile().data);
  const found = useUndated({ warehouseId, size: 1, enabled: kept }).data;
  if (!kept || !found?.total) return null;
  return (
    <Panel title={tf("{items} من غير تاريخ صلاحية", { items: items(found.total) })}>
      <div className={`${PAD} grid gap-3 text-[15px] md:text-sm`}>
        <p className="text-muted-foreground">{t("الجرد بيسجّل العدد من غير تاريخ. اكتب رقم التشغيلة والتاريخ من على العلبة.")}</p>
        <div><GoTo to="/pharmacy?tab=batches&show=undated">{t("اكتب التواريخ")}</GoTo></div>
      </div>
    </Panel>
  );
}
