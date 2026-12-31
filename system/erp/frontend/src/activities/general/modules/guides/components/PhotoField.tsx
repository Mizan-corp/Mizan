// The guide's photo: optional. It is sent as soon as it is chosen, and belongs to the guide when that is saved.
import { useRef, useState } from "react";
import { ImagePlus, Upload } from "lucide-react";
import { Button } from "@/components/kit/button";
import { useErpText } from "@app/lib/erpStrings";
import { GUIDE_WORDS } from "../guidesStrings";
import { useSendPhoto } from "../api";
import { PHOTO_ACCEPT, photoProblem, photoSrc } from "../lib";
import { Field, Wrong } from "./Panel";

export default function PhotoField({ url, onChange, onBusy }: { url: string | null; onChange: (url: string | null) => void; onBusy: (busy: boolean) => void }) {
  const { t } = useErpText(GUIDE_WORDS);
  const send = useSendPhoto();
  const input = useRef<HTMLInputElement>(null);
  const [wrong, setWrong] = useState<string | null>(null);
  const src = photoSrc(url);

  const choose = async (file: File | undefined) => {
    if (!file) return;
    const problem = photoProblem(file);
    setWrong(problem);
    if (problem) return;
    onBusy(true);
    try {
      onChange((await send.mutateAsync(file)).url);
    } catch {
      setWrong("الصورة ماترفعتش. جرّب تاني.");
    } finally {
      onBusy(false);
    }
  };
  return (
    <Field>
      <span id="g-photo" className="mb-1.5 block text-sm font-medium">{t("الصورة")}</span>
      <div className="grid grid-cols-[7.75rem_minmax(0,1fr)] items-center gap-3.5 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-4.5">
        <span className="grid aspect-video place-items-center overflow-hidden rounded-lg border border-dashed border-input bg-secondary/50 text-muted-foreground has-[img]:border-0">
          {src ? <img src={src} alt="" className="size-full object-cover" /> : <ImagePlus className="size-7" aria-hidden />}
        </span>
        <div>
          <p className="mb-2.5 text-[13px] leading-relaxed text-muted-foreground">
            {src ? t("بتظهر فوق الدليل وفي الصفحة الرئيسية.") : t("اختيارية، بس الدليل بصورة شكله أحسن. الأفضل تكون بالعرض.")}
          </p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" className="h-9 px-3" disabled={send.isPending} aria-describedby="g-photo" onClick={() => input.current?.click()}>
              {send.isPending ? t("بنرفع الصورة…") : src ? t("غيّرها") : <><Upload aria-hidden />{t("اختار صورة")}</>}
            </Button>
            {src && !send.isPending && <Button type="button" variant="ghost" className="h-9 px-3 text-primary" onClick={() => { setWrong(null); onChange(null); }}>{t("شيلها")}</Button>}
          </div>
        </div>
      </div>
      {wrong && <Wrong id="g-photo-wrong">{t(wrong)}</Wrong>}
      <input ref={input} type="file" accept={PHOTO_ACCEPT} hidden aria-label={t("اختار صورة")}
             onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; void choose(file); }} />
    </Field>
  );
}
