import { CircleHelp, House, ReceiptText, ScanBarcode, Users, Wallet } from "lucide-react";

import { WorkspaceMark } from "@/components/WorkspaceMark";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import { businessName } from "@/lib/businessName";
import { useAuth } from "@/stores/auth";
import { TILL_WORDS } from "../../tillStrings";

const PLACES: [to: string, perm: string, name: string, Icon: typeof Wallet][] = [
  ["/sales", "sales", "الفواتير", ReceiptText], ["/shifts", "shifts|shifts:own", "الدرج", Wallet], ["/customers", "customers", "العملاء", Users],
];

/** The same places, as a list. */
export function Places() {
  const { t } = useErpText();
  const { can } = useAuth();
  return (
    <ul className="-mx-2 pb-1">
      {([...PLACES, ["/", "", "الرئيسية", House]] as typeof PLACES).map(([to, perm, name, Icon]) => (!perm || can(perm)) && (
        <li key={to}><TenantLink to={to} className="flex min-h-14 items-center gap-3.5 rounded-lg px-2 text-lg font-semibold active:bg-secondary"><Icon className="size-6" aria-hidden />{t(name)}</TenantLink></li>
      ))}
    </ul>
  );
}

const item = "flex flex-col items-center gap-1 rounded-xl pt-2.5 pb-2 text-[13px] font-medium text-foreground/80 hover:bg-background";

/** The till's own way around, in place of the app's menu: what a cashier goes to and comes back from. The open cart waits. */
export function Rail({ onKeys }: { onKeys: () => void }) {
  const { t, locale } = useErpText(TILL_WORDS);
  const { tenant, can } = useAuth();
  const brand = businessName(tenant?.login_config, tenant?.name, locale === "ar");
  return (
    <nav aria-label={t("الكاشير")} className="no-print flex min-h-0 flex-col gap-1 overflow-y-auto border-e border-line bg-card px-1.5 py-3 xl:px-2">
      <TenantLink to="/" title={brand || t("الرئيسية")} className="mb-3 grid h-13 place-items-center"><WorkspaceMark name={brand} logoUrl={tenant?.logo_url} size="lg" tone="rail" /></TenantLink>
      <span aria-current="page" className="flex flex-col items-center gap-1 rounded-xl bg-secondary pt-2.5 pb-2 text-[13px] font-bold text-primary"><ScanBarcode className="size-6" aria-hidden />{t("البيع")}</span>
      {PLACES.map(([to, perm, name, Icon]) => can(perm) && <TenantLink key={to} to={to} className={item}><Icon className="size-6" aria-hidden />{t(name)}</TenantLink>)}
      <button type="button" onClick={onKeys} className={`${item} mt-auto pointer-coarse:hidden`}><CircleHelp className="size-6" aria-hidden />{t("المفاتيح")}</button>
    </nav>
  );
}
