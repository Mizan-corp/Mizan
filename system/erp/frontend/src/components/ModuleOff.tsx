import type { ReactNode } from "react";
import { Lock } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/kit/empty";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import "./shellStrings";

/** In place of a page whose module is off. `children`: what the module still has to finish here, under it. */
export function ModuleOff({ children }: { children?: ReactNode }) {
  const { t } = useErpText();
  const mayTurnOn = useAuth((s) => s.can)("settings");
  return (
    <Empty className="mx-auto mt-16 max-w-md border border-dashed max-sm:mt-6">
      <EmptyHeader>
        <EmptyMedia variant="icon"><Lock aria-hidden /></EmptyMedia>
        <EmptyTitle role="heading" aria-level={1}>{t("الوحدة دي مقفولة")}</EmptyTitle>
        <EmptyDescription>{t(mayTurnOn ? "تقدر تشغّلها من «الوحدات»." : "اطلب من صاحب المحل يشغّلها.")}</EmptyDescription>
      </EmptyHeader>
      {(mayTurnOn || children) && (
        <EmptyContent>
          {children}
          {mayTurnOn && (
            <Button nativeButton={false} variant={children ? "outline" : "default"} render={<TenantLink to="/settings/modules" />} className="h-11 max-sm:w-full">
              {t("الوحدات")}
            </Button>
          )}
        </EmptyContent>
      )}
    </Empty>
  );
}
