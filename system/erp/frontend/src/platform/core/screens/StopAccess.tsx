import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Button, ErrorBox, Modal, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import "./usersStrings";

interface OpenShift { id: string; cashier_name?: string | null; warehouse_id: string | null; started_at: string; till_seen_at?: string | null }

/** Stopping someone's access: what happens at once, what stays, and what may still be waiting (an open shift,
 * sales on a till with no connection). Afterwards it stays open only to lead to closing their shift. */
export function StopAccessDialog({ user, sells, onClose }: { user: { id: string; full_name: string }; sells: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { tenantTo } = useTenantNav();
  const { t, tf } = useErpText();
  const can = useAuth((s) => s.can);
  const closes = useAuth((s) => !!s.user?.is_manager) || can("supervise");
  const shifts = useQuery({
    queryKey: ["shifts", "open-of", user.id],
    queryFn: () => api.get<OpenShift[]>("/shifts", { cashier_id: user.id, open_only: "true" }),
    enabled: can("shifts"),
    retry: false,
  });
  const open = shifts.data ?? [];
  const stop = useMutation({
    mutationFn: () => api.put(`/users/${user.id}/access`, { active: false }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["users"] });
      if (!open.length || !closes) onClose();
    },
  });
  const name = `\u2068${user.full_name}\u2069`;
  return (
    <Modal open onClose={onClose} title={tf(stop.isSuccess ? "دخول {name} اتوقف" : "إيقاف دخول {name}", { name })}>
      <div className="flex flex-col gap-4 text-sm leading-6">
        {!stop.isSuccess && (
          <p>{t("هيخرج من كل الأجهزة على طول ومش هيقدر يدخل تاني. اسمه وفواتيره وكل اللي عمله بيفضلوا زي ما هم، وتقدر ترجّع دخوله في أي وقت.")}</p>
        )}
        {open.map((s) => (
          <div key={s.id} className="flex flex-col gap-2 rounded-lg border border-line bg-muted/40 p-3">
            <p>{tf("عنده وردية مفتوحة من {when}، وهتفضل مفتوحة لحد ما مدير يعدّ الدرج ويقفلها.", { when: dateTime(s.started_at) })}</p>
            {s.till_seen_at && <p className="font-bold">{tf("آخر مرة جهازه اتصل بالنت: {when}.", { when: dateTime(s.till_seen_at) })}</p>}
            {closes && (
              <Button variant={stop.isSuccess ? "default" : "outline"} className="h-11 self-start" onClick={() => nav(tenantTo("/shifts"), { state: { closeShift: s } })}>
                {t("عدّ الدرج واقفل الوردية")}
              </Button>
            )}
          </div>
        ))}
        {!stop.isSuccess && sells && !shifts.isSuccess && !shifts.isLoading && (
          <p>{t("لو عنده وردية مفتوحة، هتفضل مفتوحة لحد ما مدير يعدّ الدرج ويقفلها.")}</p>
        )}
        {!stop.isSuccess && sells && (
          <p className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-warning-ink">
            {t("لو كان بيبيع والنت مقطوع، ممكن يكون على جهازه فواتير لسه ما اتبعتتش. الأحسن توصّل الجهاز بالنت الأول وهو لسه داخل، وتستنى لحد ما تتبعت. ولو وقفته قبلها، ادخل بحسابك على نفس الجهاز وابعتها إنت، وهتتسجل باسمه.")}
          </p>
        )}
        {stop.isError && <ErrorBox message={(stop.error as Error).message} />}
        <div className="flex gap-2">
          {!stop.isSuccess && (
            <Button variant="danger" className="h-11 flex-1 font-bold" disabled={stop.isPending || shifts.isLoading} onClick={() => stop.mutate()}>
              {stop.isPending ? <Spinner /> : t("وقّف دخوله")}
            </Button>
          )}
          <Button variant="ghost" className="h-11 flex-1" onClick={onClose}>{t(stop.isSuccess ? "بعدين" : "رجوع")}</Button>
        </div>
      </div>
    </Modal>
  );
}
