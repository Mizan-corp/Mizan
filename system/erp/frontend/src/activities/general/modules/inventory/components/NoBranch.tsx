// The stock and stocktaking screens for someone who works in no branch yet: why there is nothing here, and
// who can change that. Without it the page is empty, or shows a stock worth 0.00 that nobody has.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { Button } from "@/components/kit/button";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { GoTo, Notice, TAP } from "../stocktake/parts";
import { useWords } from "../stocktake/words";

export function NoBranch() {
  const { t, tf, names } = useWords();
  const can = useAuth((s) => s.can);
  const me = useAuth((s) => s.user?.full_name ?? "");
  const client = useQueryClient();
  const { total } = useBranch();
  const setsIt = can("users"), adds = can("settings");
  const who = useQuery({ queryKey: ["branch-setters"], queryFn: () => api.get<string[]>("/users/branch-setters"), enabled: total > 0 && !setsIt });
  const again = <Button variant="outline" className={TAP} onClick={() => client.invalidateQueries({ queryKey: ["warehouses"] })}>{t("جرّب تاني")}</Button>;
  const icon = <Building2 className="size-8" aria-hidden />;
  if (!total) return (
    <Notice icon={icon} title={t("لسه مفيش فرع")} text={t(adds ? "المخزون والجرد بيبقوا في فرع. ضيف أول فرع، وكل الناس هتشتغل فيه." : "المخزون والجرد بيبقوا في فرع. اطلب من صاحب المحل يضيف أول فرع.")}>
      {adds && <GoTo primary to="/inventory/warehouses">{t("ضيف فرع")}</GoTo>}{again}
    </Notice>
  );
  return (
    <Notice icon={icon} title={t("حسابك لسه مش على فرع")} text={setsIt
      ? t("المخزون والجرد بيبقوا في فرع. افتح «المستخدمون والصلاحيات»، دوس «الفروع» عند اسمك، واختار فرعك.")
      : tf("المخزون والجرد بيبقوا في فرع. اطلب من {who} يفتح «المستخدمون والصلاحيات»، ويدوس «الفروع» عند {me}، ويختار فرعك.",
        { who: who.data?.length ? names([who.data[0]]) : t("صاحب المحل"), me: names([me]) })}>
      {setsIt && <GoTo primary to="/users">{t("افتح المستخدمين")}</GoTo>}{again}
    </Notice>
  );
}
