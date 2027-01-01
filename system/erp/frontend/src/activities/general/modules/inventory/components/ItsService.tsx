import { Link } from "react-router-dom";
import { buttonVariants } from "@/components/kit/button";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import "../inventoryStrings";

/** A product that is one of the shop's services: where its name and price are changed. */
export function ItsService({ id }: { id: string }) {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const opens = useAuth((s) => s.can("helpdesk:view"));
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line px-3 py-2 text-sm">
      <span>{t("دي خدمة من صفحة «الخدمات»: اسمها وسعرها بيتغيّروا من هناك.")}</span>
      {opens && <Link to={`${tenantTo("/helpdesk")}?open=${id}`} className={buttonVariants({ size: "sm", className: "pointer-coarse:h-11" })}>{t("افتح الخدمة")}</Link>}
    </div>
  );
}
