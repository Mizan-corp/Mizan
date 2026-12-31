// The home's notice that the month nears the plan's invoices, only for who runs the workspace: the
// subscription is theirs to read (`settings`).
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { buttonVariants } from "@/components/kit/button";
import { InvoiceLimitNotice, upgradeLabel, type InvoiceQuota } from "@/features/billing/InvoiceLimitNotice";
import { useI18nStore } from "@/i18n";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useTenantNav } from "@app/lib/tenant";

export function HomeInvoiceLimitNotice() {
  const runs = useAuth((s) => s.can("settings"));
  const lang = useI18nStore((s) => s.locale);
  const { tenantTo } = useTenantNav();
  const { data } = useQuery({
    queryKey: ["billing", "subscription"],
    queryFn: () => api.get<{ quotas: { monthly_sales: InvoiceQuota } }>("/billing/subscription"),
    enabled: runs,
  });
  if (!runs || !data) return null;
  return (
    <InvoiceLimitNotice quota={data.quotas.monthly_sales} lang={lang}
      action={<Link to={tenantTo("/settings/plan")} className={buttonVariants({ size: "sm" })}>{upgradeLabel(lang)}</Link>} />
  );
}
