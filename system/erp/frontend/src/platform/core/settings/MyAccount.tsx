import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { ArrowUpRight, KeyRound } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { ApiError, api } from "@/lib/api";
import { appUrl } from "@/lib/urls";
import { useAuth } from "@/stores/auth";
import { cn } from "@/lib/utils";
import { Editor } from "@app/framework/settings/Editor";
import { FIELD } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { HELP, LINE, PANEL, ROW, SHORTEST_PASSWORD } from "./parts";
import "./strings";

/** Who is signed in here, and their password. An owner has one for everything, changed in the owner panel. */
export default function MyAccount() {
  const { t, named } = useErpText();
  const user = useAuth((s) => s.user);
  const [changing, setChanging] = useState(false);
  if (!user) return null;
  const line = "flex items-center justify-between gap-6", button = "h-11 shrink-0 bg-card md:h-10";
  return (
    <>
      <div className={cn(PANEL, LINE)}>
        <div className={cn(ROW, line)}>
          <div className="min-w-0"><p className="font-medium"><bdi>{user.full_name}</bdi></p><p className={HELP}><bdi>{user.acting_role ? named(user.acting_role.name, user.acting_role.name_en) : user.role}</bdi></p></div>
          <bdi dir="ltr" className="min-w-0 truncate text-muted-foreground">{user.username}</bdi>
        </div>
        <div className={cn(ROW, line)}>
          <div className="min-w-0"><p className="font-medium">{t("كلمة السر")}</p>{user.is_owner && <p className={HELP}>{t("بتتغيّر من لوحة المالك.")}</p>}</div>
          {user.is_owner
            ? <Button variant="outline" className={button} nativeButton={false} render={<a href={appUrl("owner", "/")} />}>{t("افتح لوحة المالك")}<ArrowUpRight className="size-4 rtl:-scale-x-100" aria-hidden /></Button>
            : <Button variant="outline" className={button} onClick={() => setChanging(true)}><KeyRound className="size-4 max-sm:hidden" aria-hidden />{t("غيّرها")}</Button>}
        </div>
      </div>
      <Editor title={t("كلمة سر جديدة")} open={changing} onClose={() => setChanging(false)}><MyPassword onDone={() => setChanging(false)} /></Editor>
    </>
  );
}

function MyPassword({ onDone }: { onDone: () => void }) {
  const { t } = useErpText();
  const { toast } = useToast();
  const setToken = useAuth((s) => s.setToken), signedInHere = useAuth((s) => !!s.token);
  const id = useId();
  const [now, setNow] = useState("");
  const [next, setNext] = useState("");
  const [wrong, setWrong] = useState<{ now?: string; next?: string }>({});
  const point = (at: "now" | "next", why: string) => { setWrong({ [at]: why }); document.getElementById(`${id}-${at}`)?.focus(); };
  const save = useMutation({
    mutationFn: (sent: { current_password: string; new_password: string }) => api.put<{ access_token: string }>("/auth/me/password", sent),
    onSuccess: (answer) => {
      if (signedInHere) setToken(answer.access_token); // every other session has ended
      toast("success", t("كلمة السر اتغيّرت."));
      onDone();
    },
    onError: (e) => { if (e instanceof ApiError && e.status === 400) point("now", t("كلمة السر دي مش صح.")); },
  });
  const field = (at: "now" | "next", label: string, value: string, set: (value: string) => void, help?: string) => (
    <div>
      <label htmlFor={`${id}-${at}`} className="mb-1.5 block text-sm font-medium">{label}</label>
      <input id={`${id}-${at}`} type="password" dir="ltr" autoFocus={at === "now"} autoComplete={at === "now" ? "current-password" : "new-password"} maxLength={128} value={value}
        onChange={(e) => { set(e.target.value); setWrong({}); }} aria-invalid={wrong[at] ? true : undefined} aria-describedby={wrong[at] || help ? `${id}-${at}-says` : undefined} className={cn(FIELD, "h-11 rtl:text-right md:h-10")} />
      {(wrong[at] || help) && <p id={`${id}-${at}-says`} role={wrong[at] ? "alert" : undefined} className={cn("mt-1.5 text-[13px]", wrong[at] ? "text-destructive-ink" : "text-muted-foreground")}>{wrong[at] ?? help}</p>}
    </div>
  );
  return (
    <form noValidate className="space-y-4" onSubmit={(e) => {
      e.preventDefault();
      if (!now) return point("now", t("اكتب كلمة السر اللي بتدخل بيها دلوقتي."));
      if (next.length < SHORTEST_PASSWORD) return point("next", t("8 حروف أو أرقام على الأقل."));
      if (!save.isPending) save.mutate({ current_password: now, new_password: next });
    }}>
      {field("now", t("كلمة السر دلوقتي"), now, setNow)}
      {field("next", t("كلمة السر الجديدة"), next, setNext, t("8 حروف أو أرقام على الأقل. هتخرج من أي جهاز تاني داخل بحسابك."))}
      {save.isError && !wrong.now && <p role="alert" className="text-[13px] text-destructive-ink">{(save.error as Error).message || t("ماتحفظش. جرّب تاني.")}</p>}
      <div className="flex gap-2 pt-1">
        <Button type="submit" className="h-11 px-7 max-sm:flex-1 md:h-10 md:px-5" disabled={save.isPending}>{t(save.isPending ? "بنحفظ…" : "احفظ")}</Button>
        <Button type="button" variant="outline" className="h-11 bg-card px-6 max-sm:flex-1 md:h-10 md:px-4" onClick={onDone}>{t("إلغاء")}</Button>
      </div>
    </form>
  );
}
