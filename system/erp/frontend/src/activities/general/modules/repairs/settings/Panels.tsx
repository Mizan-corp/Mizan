import type { ReactNode } from "react";
import { ErrorBox } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { GoRow } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { useFieldRecords } from "@app/platform/settings/screens/FieldsSettings";
import { CustomerSteps, useStageRecords } from "@app/platform/settings/screens/StagesSettings";
import "./strings";

const RECORD = "repair_ticket";
const LINE = "max-w-[47.5rem]"; // as wide as the panels of settings above

/** What there is now, and the page that changes it. */
function Panel({ query, wrong, children, to, label }: { query: { isPending: boolean; isError: boolean; refetch: () => unknown }; wrong: string; children: ReactNode; to: string; label: string }) {
  const { t } = useErpText();
  if (query.isPending) return <div role="status" aria-label={t("جاري التحميل")}><Skeleton className={`h-28 w-full rounded-lg ${LINE}`} /></div>;
  if (query.isError) return <div className={LINE}><ErrorBox message={wrong} onRetry={() => void query.refetch()} /></div>;
  return (
    <div className={`overflow-hidden rounded-lg border border-border bg-card ${LINE}`}>
      {children && <div className="border-b border-border px-4 py-4 sm:px-5">{children}</div>}
      <GoRow to={to} label={label} />
    </div>
  );
}

/** The stages as a customer reads them while following the device. */
export function RepairStages() {
  const { t } = useErpText();
  const query = useStageRecords();
  const steps = query.data?.records.find((r) => r.record === RECORD)?.steps ?? [];
  return (
    <Panel query={query} wrong={t("المراحل ماتحمّلتش.")} to={`/settings/stages/${RECORD}`} label={t("غيّر أسماء المراحل أو اخفي منها")}>
      {steps.length > 0 && <CustomerSteps steps={steps} />}
    </Panel>
  );
}

/** What a ticket asks about a device. */
export function RepairDevice() {
  const { t, en, named } = useErpText();
  const query = useFieldRecords();
  const names = (query.data?.records.find((r) => r.record === RECORD)?.fields ?? []).filter((f) => !f.hidden).map((f) => named(f.label || f.key, f.label_en));
  return (
    <Panel query={query} wrong={t("الخانات ماتحمّلتش.")} to={`/settings/fields/${RECORD}`} label={t("ضيف خانة أو اخفي واحدة")}>
      {names.length > 0 && <p className="text-sm leading-relaxed">{names.join(en ? ", " : "، ")}</p>}
    </Panel>
  );
}
