import { ArrowLeft } from "lucide-react";
import { appUrl } from "@/lib/urls";
import { useAuth } from "@/stores/auth";
import { daysUntil, useAccess } from "@app/lib/access";
import { useErpText } from "@app/lib/erpStrings";
import "./planEndStrings";

const WARN_DAYS = 7;

/** The owner's next step: the workspace's page in the owner panel, with its plan and how to pay. */
export function HowToPay({ className = "" }: { className?: string }) {
  const { t } = useErpText();
  const id = useAuth((s) => s.tenant?.id);
  return (
    <a href={appUrl("owner", id ? `/workspaces/${id}` : "/")} className={`inline-flex items-center gap-1 font-bold text-primary underline hover:opacity-90 pointer-coarse:min-h-11 ${className}`}>
      {t("كيف تدفع")}
      <ArrowLeft className="size-4 ltr:rotate-180" aria-hidden />
    </a>
  );
}

/** On every screen: why the workspace is read-only, to everyone in it, and before that a week's notice to the owner
 * (#66). An on-site install has its licence's own banner. */
export function PlanEndBanner() {
  const access = useAccess();
  const name = useAuth((s) => s.tenant?.name ?? "");
  const { t, tf } = useErpText();
  if (!access || access.ended === "licence") return null;
  const bar = "no-print flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b px-4 text-center text-sm";

  if (access.ended) {
    return (
      <div role="status" className={`${bar} border-destructive/30 bg-destructive/15 py-2.5 text-foreground`}>
        <strong className="text-destructive-ink">
          {tf(access.ended === "trial" ? "انتهت الفترة التجريبية لـ«{name}»" : "انتهى اشتراك «{name}»", { name })}
        </strong>
        <span>
          {t(access.pays ? "النظام للعرض فقط: لا بيع ولا إضافة ولا تعديل. بياناتك محفوظة، ويعود كل شيء بعد تأكيد الدفع."
            : "النظام للعرض فقط: لا بيع ولا إضافة ولا تعديل، والبيانات محفوظة. كلّم صاحب المحل.")}
        </span>
        {access.pays && <HowToPay />}
      </div>
    );
  }

  if (!access.pays || !access.ends_at) return null;
  const n = daysUntil(access.ends_at);
  if (n > WARN_DAYS) return null; // a trial's date is in the sidebar until then
  const when = n <= 0 ? t("اليوم") : n === 1 ? t("غدًا") : n === 2 ? t("بعد يومين") : tf("بعد {n} أيام", { n });
  return (
    <div role="status" className={`${bar} border-warning/30 bg-warning/10 py-2`}>
      <strong>{tf(access.trial ? "تنتهي التجربة المجانية {when}" : "ينتهي الاشتراك {when}", { when })}</strong>
      <span>{t("بعدها يصبح النظام للعرض فقط. ادفع قبلها ليستمر البيع بدون توقف.")}</span>
      <HowToPay />
    </div>
  );
}
