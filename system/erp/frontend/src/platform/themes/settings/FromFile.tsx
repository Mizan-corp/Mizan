import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Upload } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Editor } from "@app/framework/settings/Editor";
import { HELP, ROW } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import { ThemePicture } from "../components/ThemePicture";
import { type Theme, useThemes } from "../data";
import "./strings";

interface Package { id: string; name: string; name_en?: string | null; description: string; version: string; developer: string; installed_version: string | null; swatches: string[]; radius?: string }

/** The looks developers made, installed from their files. They are worn from the look's own page. */
export default function FromFile() {
  const { t, tf, named } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [asked, setAsked] = useState<{ file: File; look: Package } | null>(null);
  const [removing, setRemoving] = useState<Theme | null>(null);
  const looks = useThemes().data?.items.filter((x) => x.source === "package") ?? [];
  const failed = (e: unknown) => toast("error", (e as Error).message || t("ماتمّتش. جرّب تاني."));
  const send = <T,>(path: string, file: File) => { const f = new FormData(); f.append("file", file); return api.postForm<T>(path, f); };
  const done = (said: string) => { toast("success", said); setAsked(null); setRemoving(null); void qc.invalidateQueries({ queryKey: ["themes"] }); };

  const inspect = useMutation({ mutationFn: async (file: File) => ({ file, look: await send<Package>("/themes/packages/inspect", file) }), onSuccess: setAsked, onError: failed });
  const install = useMutation({ mutationFn: ({ file }: { file: File }) => send<Package>("/themes/packages/install", file), onSuccess: (x) => done(tf("«{name}» اتركّب. اختاره من «الشكل وصفحة الدخول».", { name: named(x.name, x.name_en) })), onError: failed });
  const remove = useMutation({ mutationFn: (x: Theme) => api.del(`/themes/${encodeURIComponent(x.id)}`), onSuccess: (_, x) => done(tf("«{name}» اتشال", { name: named(x.name, x.name_en) })), onError: failed });
  return (
    <div>
      {looks.map((x) => (
        <div key={x.id} className={cn(ROW, "flex flex-wrap items-center justify-between gap-x-6 gap-y-2")}>
          <div className="min-w-0">
            <p className="font-medium"><bdi>{named(x.name, x.name_en)}</bdi> <span dir="ltr" className="ms-1 text-[13px] font-normal text-muted-foreground">{x.version}</span></p>
            <p className={HELP}>{tf("من {who}", { who: x.developer ?? "" })}</p>
          </div>
          {x.current ? <span className="text-[13px] text-muted-foreground">{t("ده شكل المحل دلوقتي")}</span>
            : <Button variant="ghost" className="h-11 text-destructive-ink md:h-10" aria-label={tf("شيل «{name}»", { name: named(x.name, x.name_en) })} onClick={() => setRemoving(x)}>{t("شيله")}</Button>}
        </div>
      ))}
      <div className={cn(ROW, "flex flex-wrap items-center gap-x-4 gap-y-2")}>
        <input ref={input} type="file" accept=".mzm,application/zip" hidden onChange={(e) => { const file = e.target.files?.[0]; if (file) inspect.mutate(file); e.target.value = ""; }} />
        <Button variant="outline" className="h-11 bg-card md:h-10" disabled={inspect.isPending} onClick={() => input.current?.click()}>
          {inspect.isPending ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <Upload className="size-4" aria-hidden />}{t("ركّب شكل من ملف")}
        </Button>
        <span className="text-[13px] text-muted-foreground">{t("ألوان وخطوط بس. مش بيوصل لبياناتك.")}</span>
      </div>
      <Editor open={!!asked} onClose={() => setAsked(null)} title={asked ? tf(asked.look.installed_version ? "نحدّث «{name}»؟" : "نركّب «{name}»؟", { name: named(asked.look.name, asked.look.name_en) }) : ""}>
        {asked && (
          <div className="space-y-4 text-sm">
            <ThemePicture swatches={asked.look.swatches} radius={asked.look.radius} />
            <p className="text-muted-foreground">{tf("من {who} · الإصدار {version}", { who: asked.look.developer, version: asked.look.version })}{asked.look.installed_version && ` (${tf("عندك دلوقتي {version}", { version: asked.look.installed_version })})`}</p>
            {asked.look.description && <p>{asked.look.description}</p>}
            <p>{t("شكل المحل مش هيتغيّر غير لما تختاره.")}</p>
            <div className="flex gap-2">
              <Button className="h-11 md:h-10" disabled={install.isPending} onClick={() => install.mutate(asked)}>{install.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t(asked.look.installed_version ? "حدّثه" : "ركّبه")}</Button>
              <Button variant="ghost" className="h-11 md:h-10" onClick={() => setAsked(null)}>{t("إلغاء")}</Button>
            </div>
          </div>
        )}
      </Editor>
      <Editor open={!!removing} onClose={() => setRemoving(null)} title={removing ? tf("تشيل «{name}»؟", { name: named(removing.name, removing.name_en) }) : ""}>
        {removing && (
          <div className="space-y-4 text-sm">
            <p>{t("تقدر تركّبه تاني من ملفه.")}</p>
            <div className="flex gap-2">
              <Button variant="destructive" className="h-11 md:h-10" disabled={remove.isPending} onClick={() => remove.mutate(removing)}>{remove.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t("شيله")}</Button>
              <Button variant="ghost" className="h-11 md:h-10" onClick={() => setRemoving(null)}>{t("إلغاء")}</Button>
            </div>
          </div>
        )}
      </Editor>
    </div>
  );
}
