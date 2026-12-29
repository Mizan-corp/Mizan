import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Card } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import "../posStrings";

/** A person's name inside a sentence of either direction. */
const isolated = (name: string) => `\u2068${name}\u2069`;

/** The till or shifts for a user with no branch yet (#171): what to do, and who can do it. */
export function NoBranch({ title }: { title: string }) {
  const qc = useQueryClient();
  const { t, tf } = useErpText();
  const can = useAuth((s) => s.can);
  const me = useAuth((s) => s.user?.full_name ?? ""), id = useAuth((s) => s.user?.id ?? "");
  const { total } = useBranch();
  const setsIt = can("users");
  const who = useQuery({
    queryKey: ["branch-setters"],
    queryFn: () => api.get<string[]>("/users/branch-setters"),
    enabled: total > 0 && !setsIt,
  });
  const names = who.data?.length ? who.data.map(isolated).join(t(" أو ")) : t("المدير");
  const text = total === 0
    ? t(can("settings")
        ? "البيع يكون من فرع له مخزون. أضف أول فرع من «الفروع والمخازن»، وسيعمل فيه كل المستخدمين تلقائيًا."
        : "البيع يكون من فرع له مخزون. اطلب من المدير إضافة أول فرع من «الفروع والمخازن»، وسيعمل فيه كل المستخدمين تلقائيًا.")
    : setsIt
      ? t("صلاحيتك تسمح بذلك: افتح صفحتك في «الموظفين والصلاحيات»، واختر فرعك.")
      : tf("اطلب من {names} أن يفتح «الموظفين والصلاحيات»، ثم {me}، ويختار فرعك.", { names, me: isolated(me) });
  const go = total === 0 ? (can("settings") ? { to: "/settings/branches", label: t("الفروع والمخازن") } : null)
    : setsIt ? { to: `/settings/staff/${id}`, label: t("افتح صفحتك") } : null;

  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight">{t(title)}</h1>
      <Card className="mx-auto flex w-full max-w-xl flex-col items-center gap-4 p-6 text-center sm:p-8">
        <span className="grid size-12 place-items-center rounded-full bg-warning/10 text-warning-ink"><Building2 className="size-6" aria-hidden /></span>
        <div role="status" className="flex flex-col gap-2">
          <h2 className="text-lg font-bold">{t(total === 0 ? "لا يوجد فرع في المنشأة بعد" : "حسابك غير مسند إلى فرع بعد")}</h2>
          {total > 0 && <p className="text-sm text-muted-foreground">{t("البيع وفتح الوردية يكونان في فرع محدد. الحل خطوة واحدة:")}</p>}
          <p className="text-sm leading-7">{text}</p>
          {!go && <p className="text-sm text-muted-foreground">{t("بعدها اضغط «إعادة المحاولة» هنا. لا تحتاج إلى تسجيل الدخول من جديد.")}</p>}
        </div>
        <div className="flex flex-wrap justify-center gap-2">
          {go && <Button nativeButton={false} render={<TenantLink to={go.to} />} className="h-11">{go.label}</Button>}
          <Button variant={go ? "outline" : "default"} className="h-11" onClick={() => qc.invalidateQueries({ queryKey: ["warehouses"] })}>
            {t("إعادة المحاولة")}
          </Button>
        </div>
      </Card>
    </div>
  );
}
