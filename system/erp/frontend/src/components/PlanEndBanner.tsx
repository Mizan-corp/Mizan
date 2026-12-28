import { ArrowLeft } from "lucide-react";
import { dayMonth } from "@/lib/format";
import { appUrl } from "@/lib/urls";
import { useAuth } from "@/stores/auth";
import { noticeDue, useAccess } from "@app/lib/access";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import "./planEndStrings";

/** The owner's next step: the workspace's page in the owner panel. `plan` takes it to the plans and how to pay. */
function HowToPay() {
  const { t } = useErpText();
  const tenant = useAuth((s) => s.tenant);
  return (
    <a href={appUrl("owner", tenant ? `/workspaces/${tenant.id}?plan=${tenant.plan}` : "/")} className="inline-flex items-center gap-1 font-bold text-primary underline hover:opacity-90 pointer-coarse:min-h-11">
      {t("كيف تدفع")}
      <ArrowLeft className="size-4 ltr:rotate-180" aria-hidden />
    </a>
  );
}

/** On every screen: why the workspace is read-only, to everyone in it, and before that a week's notice to the owner
 * (#66). An on-site install has its licence's own banner. */
export function PlanEndBanner() {
  const access = useAccess();
  const reachable = useConnection((s) => s.reachable);
  const { t, tf } = useErpText();
  if (!access || !noticeDue(access)) return null;
  const bar = "no-print flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b px-4 text-center text-sm";

  if (access.ended) {
    return (
      <div role="status" className={`${bar} border-destructive/30 bg-destructive/15 py-2.5 text-foreground`}>
        <strong className="text-destructive-ink">
          {t(access.ended === "trial" ? "انتهت الفترة التجريبية" : "انتهى الاشتراك")}
        </strong>
        <span className="text-balance">
          {t(access.pays ? "النظام للعرض فقط: لا بيع ولا إضافة ولا تعديل. بياناتك محفوظة، ويعود كل شيء بعد تأكيد الدفع."
            : "النظام للعرض فقط: لا بيع ولا إضافة ولا تعديل، والبيانات محفوظة. كلّم صاحب المحل.")}
        </span>
        {access.pays && <HowToPay />}
      </div>
    );
  }

  // Without a connection the count is as old as the last answer: the date is said instead.
  const n = reachable ? access.days_left! : null;
  const when = n === null ? tf("في {date}", { date: dayMonth(access.ends_at) }) : n === 2 ? t("خلال يومين") : tf("خلال {n} أيام", { n });
  return (
    <div role="status" className={`${bar} border-warning/30 bg-warning/10 py-2`}>
      <strong>
        {n !== null && n <= 1 ? t(access.trial ? "آخر يوم في التجربة" : "آخر يوم في الاشتراك")
          : tf(access.trial ? "تنتهي التجربة المجانية {when}" : "ينتهي الاشتراك {when}", { when })}
      </strong>
      <span className="text-balance">{t("بعدها يصبح النظام للعرض فقط. ادفع قبلها ليستمر البيع بدون توقف.")}</span>
      <HowToPay />
    </div>
  );
}
