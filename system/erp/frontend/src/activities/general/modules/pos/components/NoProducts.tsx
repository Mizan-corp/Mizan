import { Package } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import "../posStrings";

/** Under the products a search shows, when it found more than those. */
export function MoreProducts({ className }: { className: string }) {
  const { t } = useErpText();
  return <p role="status" className={`text-center text-sm text-muted-foreground ${className}`}>{t("فيه أصناف تاني، اكتب أكتر من الاسم")}</p>;
}

/** The till's list with nothing in it: the search found nothing, or the shop has nothing to sell yet. */
export function NoProducts({ searched }: { searched: boolean }) {
  const { t } = useErpText();
  const adds = useAuth((s) => s.can)("inventory");
  return (
    <div role="status" className="precision-surface flex flex-col items-center gap-1 rounded-xl p-12 text-center text-muted-foreground">
      <Package size={40} className="mb-1 text-muted-foreground/40" aria-hidden />
      <p className="font-semibold text-foreground">{t(searched ? "لا توجد منتجات مطابقة للبحث" : "لا توجد أصناف للبيع بعد")}</p>
      <p className="text-xs">
        {t(searched ? "تأكد من رقم الباركود أو ابحث باسم المنتج"
          : adds ? "أضف أول صنف بسعره، وسيظهر هنا." : "اطلب من المدير إضافة الأصناف، وستظهر هنا.")}
      </p>
      {!searched && adds && <Button nativeButton={false} render={<TenantLink to="/products" />} className="mt-3 h-11">{t("إضافة الأصناف")}</Button>}
    </div>
  );
}
