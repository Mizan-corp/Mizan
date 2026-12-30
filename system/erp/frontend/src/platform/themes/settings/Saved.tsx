import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { applyTheme, type ThemePack } from "@/lib/theme";
import { cn } from "@/lib/utils";
import { FIELD, HELP, ROW } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { useThemes } from "../data";
import "./strings";

interface Look { id: string; name: string; theme: string; palette: string | null; fonts: { body?: string } }

/** Looks the shop kept by a name, to go back to: colours and font together. The last one it changed to is kept by itself. */
export default function Saved() {
  const { t, tf, named } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [name, setName] = useState("");
  const themes = useThemes().data;
  const looks = useQuery({ queryKey: ["theme-profiles"], queryFn: () => api.get<{ items: Look[] }>("/themes/profiles") });
  const failed = (e: unknown) => toast("error", (e as Error).message || t("ماتمّتش. جرّب تاني."));
  const readAgain = () => { for (const key of ["theme-profiles", "themes", "settings-pages"]) void qc.invalidateQueries({ queryKey: [key] }); };
  const wear = useMutation({ mutationFn: (x: Look) => api.post<ThemePack>(`/themes/profiles/${x.id}/apply`), onSuccess: (theme, x) => { applyTheme(theme); toast("success", tf("المحل لبس «{name}»", { name: x.name })); readAgain(); }, onError: failed });
  const keep = useMutation({ mutationFn: (as: string) => api.post<Look>("/themes/profiles", { name: as }), onSuccess: () => { setName(""); readAgain(); }, onError: failed });
  const drop = useMutation({ mutationFn: (x: Look) => api.del(`/themes/profiles/${x.id}`), onSuccess: readAgain, onError: failed });
  if (looks.isPending) return <div className={ROW}><Skeleton className="h-11 w-full" role="status" aria-label={t("جاري التحميل")} /></div>;
  if (looks.isError) return <p role="alert" className={ROW}>{t("الأشكال المحفوظة ماتحمّلتش.")} <Button variant="link" className="h-11 px-1 underline md:h-9" onClick={() => void looks.refetch()}>{t("جرّب تاني")}</Button></p>;
  const made = (x: Look) => {
    const colours = themes?.items.find((c) => c.id === (x.palette || x.theme));
    return [colours && named(colours.name, colours.name_en), x.fonts.body && tf("خط {name}", { name: x.fonts.body })].filter(Boolean).join(" · ");
  };
  return (
    <div>
      {looks.data.items.map((x) => (
        <div key={x.id} className={cn(ROW, "flex flex-wrap items-center justify-between gap-x-6 gap-y-2")}>
          <div className="min-w-0"><p className="font-medium"><bdi>{x.name}</bdi></p><p className={HELP}>{made(x)}</p></div>
          <span className="flex gap-2">
            <Button variant="outline" className="h-11 bg-card md:h-10" disabled={wear.isPending} aria-label={tf("البس «{name}»", { name: x.name })} onClick={() => wear.mutate(x)}>
              {wear.isPending && wear.variables.id === x.id && <Loader2 className="size-4 animate-spin" aria-hidden />}{t("البسه")}
            </Button>
            <Button variant="ghost" className="h-11 text-destructive-ink md:h-10" disabled={drop.isPending} aria-label={tf("شيل «{name}»", { name: x.name })} onClick={() => drop.mutate(x)}>{t("شيله")}</Button>
          </span>
        </div>
      ))}
      <form className={ROW} onSubmit={(e) => { e.preventDefault(); if (name.trim().length > 1) keep.mutate(name.trim()); }}>
        <label htmlFor="keep-look" className="font-medium">{t("احفظ شكل المحل دلوقتي باسم")}</label>
        <div className="mt-1.5 flex gap-2">
          <input id="keep-look" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} placeholder={t("مثلًا: شكل رمضان")} className={cn(FIELD, "h-11 min-w-0 flex-1 md:h-10")} />
          <Button type="submit" variant="outline" className="h-11 bg-card md:h-10" disabled={name.trim().length < 2 || keep.isPending}>{t("احفظه")}</Button>
        </div>
      </form>
    </div>
  );
}
