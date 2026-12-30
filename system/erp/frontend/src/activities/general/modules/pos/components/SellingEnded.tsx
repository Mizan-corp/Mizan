import { Lock } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Card } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useSaleQueue } from "@app/lib/saleSync";
import { TenantLink } from "@app/lib/tenant";
import "../posStrings";

/** In place of the products and the cart: known before a sale is started, not when the customer pays. Why, and what
 * to do, is in the banner above it. `canClose`: the user has a shift open, which is still counted and closed.
 * `canOpen`: he has none, may open one, and sales on this device wait for it. */
export function SellingEnded({ canClose = false, canOpen = false }: { canClose?: boolean; canOpen?: boolean }) {
  const { t, tf } = useErpText();
  const saved = useSaleQueue().mine.length;
  return (
    <Card className="mx-auto flex w-full max-w-xl flex-col items-center gap-3 p-6 text-center sm:p-8">
      <span className="grid size-12 place-items-center rounded-full bg-destructive/10 text-destructive-ink"><Lock className="size-6" aria-hidden /></span>
      <div role="alert" className="flex flex-col gap-2">
        <h2 className="text-lg font-bold">{t("البيع متوقف")}</h2>
        <p className="text-sm leading-7">{t("يفتح لوحده هنا بعد التجديد.")}</p>
      </div>
      {saved > 0 && (
        <p className="text-sm leading-7 text-muted-foreground">
          {tf("على هذا الجهاز فواتير محفوظة لم تُرسل ({n}). لا تُحذف، وما بيع منها قبل الانتهاء يُرسل وحده.", { n: saved })}
        </p>
      )}
      {canClose && (
        <Button nativeButton={false} render={<TenantLink to="/shifts" />} className="h-11 font-bold max-sm:w-full">{t("اقفل الوردية")}</Button>
      )}
      {canOpen && (
        <Button nativeButton={false} render={<TenantLink to="/shifts" />} className="h-11 font-bold max-sm:w-full">{t("افتح وردية عشان تتبعت")}</Button>
      )}
    </Card>
  );
}
