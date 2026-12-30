import { ArrowUpRight, MessageCircle } from "lucide-react";
import { buttonVariants } from "@/components/kit/button";
import { whatsappHref } from "@/lib/contact";
import { date, formatNumber, pound } from "@/lib/format";
import { planById } from "@/lib/plans";
import { appUrl } from "@/lib/urls";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { HELP, LINE, PANEL } from "@app/framework/settings/SettingRow";
import { counted } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { NotYet, planName, usePlan } from "./data";

/** Until when the plan is paid, and how to renew it: a WhatsApp message to Mizan, already written. */
export default function Plan() {
  const { t, tf, en } = useErpText();
  const { user, tenant } = useAuth();
  const q = usePlan();
  if (!q.data) return <NotYet q={q} first />;
  const { plan, ends_at, days_left, ended } = q.data;
  const trial = plan === "trial", name = planName(plan, en), price = trial ? null : planById(plan)?.price_egp;
  const left = days_left === null ? "" : days_left <= 1 ? t("النهارده آخر يوم.") : en ? `${days_left} days left.` : `فاضل ${counted(days_left, ["يوم", "يومين", "{n} أيام", "{n} يوم"])}.`;
  const shop = `«${tenant?.name ?? ""}» (${tenant?.slug ?? ""})`;
  const message = trial ? tf("عايز أشترك في ميزان لمحل {shop}.", { shop })
    : [tf("عايز أجدد باقة {plan} لمحل {shop}.", { plan: name, shop }), price && tf("سعرها {price} في الشهر.", { price: `${formatNumber(price)} ${pound()}` })].filter(Boolean).join(" ");
  // The plans and their prices are the owner panel's; whoever else runs the shop reads them on Mizan's site.
  const plans = user?.is_owner && tenant ? appUrl("owner", `/workspaces/${tenant.id}?plan=${plan}`) : appUrl("website", en ? "/en/pricing" : "/pricing");

  return (
    <div className={cn(PANEL, LINE, "space-y-4 px-4 py-5 text-sm leading-relaxed sm:px-5")}>
      <div className="min-w-0 space-y-1.5">
        <h2 className="text-xl font-semibold">{trial ? t("الفترة التجريبية") : tf("باقة {plan}", { plan: name })}</h2>
        {ended ? <p className="font-medium text-destructive-ink">{tf(ended === "trial" ? "خلصت يوم {date}. النظام للعرض بس." : "المدة خلصت يوم {date}. النظام للعرض بس.", { date: date(ends_at) })}</p>
          : ends_at && <p>{t(trial ? "مجانية لحد" : "مدفوعة لحد")} <b className="font-semibold">{date(ends_at)}</b>{en ? ", " : "، "}{left}</p>}
        <p className={HELP}>{t("مفيش حاجة بتتجدد لوحدها. لو المدة خلصت، بياناتك بتفضل محفوظة وبتقدر تشوفها، والبيع بيقف لحد ما تجدد.")}</p>
      </div>
      <div className="space-y-2.5">
        <a href={whatsappHref(message)} target="_blank" rel="noreferrer" className={cn(buttonVariants(), "h-11 px-5 max-md:w-full")}><MessageCircle className="size-4" aria-hidden />{t(trial ? "اشترك" : "جدّد أو غيّر الباقة")}</a>
        <p className={HELP}>{t(trial ? "بيفتح واتساب ميزان ومكتوب فيه اسم محلك. الدفع بتحويل أو محفظة، ونفعّلها بعد ما الدفع يتأكد." : "بيفتح واتساب ميزان ومكتوب فيه باقتك وسعرها. الدفع بتحويل أو محفظة، ونفعّلها بعد ما الدفع يتأكد.")}</p>
        <a href={plans} target="_blank" rel="noreferrer" className="inline-flex min-h-11 items-center gap-1 font-medium text-primary underline-offset-4 hover:underline md:min-h-0">{t("شوف الباقات وأسعارها")}<ArrowUpRight className="size-4 rtl:-scale-x-100" aria-hidden /></a>
      </div>
    </div>
  );
}
