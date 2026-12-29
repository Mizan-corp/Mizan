/**
 * The product's picture on the product form («صورة الصنف»).
 *
 * A picture reaches the website only when it was uploaded here or from the product card's
 * «الصورة» tab: the upload route records it as this workspace's product_image file for this
 * product, and the website card shows nothing else (a pasted link from another site is refused).
 * Products entered through the form had no way to get one, because the upload lived only in the
 * card's third tab, so a whole catalogue went to the site with no pictures.
 *
 * The form keeps the chosen file until the product is saved: a new product has no id to upload
 * against before that.
 */
import { useEffect, useRef, useState } from "react";
import { ImagePlus, Trash2, X } from "lucide-react";
import { api, apiUrl } from "@/lib/api";
import { Button } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { NOT_A_PICTURE, opensAsPicture } from "@app/lib/pictures";
import "../inventoryStrings";
import { imageSrc } from "../lib";

export const PRODUCT_IMAGE_TYPES = ["image/jpeg", "image/png", "image/gif", "image/webp"];
const MAX_BYTES = 5 * 1024 * 1024;

/** Why this file can't be the product's picture, in the server's own words; null when it can. */
export function pictureProblem(file: File): string | null {
  if (!PRODUCT_IMAGE_TYPES.includes(file.type)) return "نوع الملف غير مدعوم. الأنواع المسموحة: JPEG, PNG, GIF, WebP";
  if (file.size > MAX_BYTES) return "حجم الملف يتجاوز 5 ميجابايت";
  return null;
}

export function uploadProductImage(productId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api.postForm<{ image_url: string }>(`/products/${productId}/image`, form);
}

export function uploadCategoryImage(categoryId: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return api.postForm(`/categories/${categoryId}/image`, form);
}

export function ProductPictureField({ id, current, file, onFile, name, hint, pending, onRemove }: {
  id: string;
  /** The stored picture (image_url), shown until another file is chosen. */
  current: string | null | undefined;
  file: File | null;
  onFile: (file: File | null) => void;
  name: string;
  /** Where the picture shows, and what is said while it waits for the save; a product's own words unless given. */
  hint?: string;
  pending?: string;
  /** Takes the stored picture off; no button without it. */
  onRemove?: () => void;
}) {
  const { t } = useErpText();
  const input = useRef<HTMLInputElement>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  useEffect(() => {
    if (!file) { setPreview(null); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const src = preview ?? imageSrc(current, apiUrl);

  return (
    <div className="flex items-center gap-3">
      <div className="flex size-16 shrink-0 items-center justify-center overflow-hidden rounded-lg border border-line bg-elevated">
        {src ? <img src={src} alt={name || t("صورة الصنف")} className="size-full object-cover" />
          : <ImagePlus className="size-5 text-muted" aria-hidden />}
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <input ref={input} type="file" accept={PRODUCT_IMAGE_TYPES.join(",")} className="hidden" data-testid="product-picture-input"
               onChange={(e) => {
                 const f = e.target.files?.[0];
                 e.target.value = "";
                 if (!f) return;
                 const why = pictureProblem(f);
                 setProblem(why);
                 if (why) return;
                 onFile(f);
                 void opensAsPicture(f).then((opens) => { if (!opens) { setProblem(NOT_A_PICTURE); onFile(null); } });
               }} />
        <div className="flex flex-wrap gap-2">
          <Button id={id} type="button" variant="outline" size="sm" className="max-sm:h-11" onClick={() => input.current?.click()}>
            <ImagePlus className="size-4" /> {src ? t("تغيير الصورة") : t("رفع صورة")}
          </Button>
          {file && (
            <Button type="button" variant="ghost" size="sm" className="max-sm:h-11" onClick={() => { onFile(null); setProblem(null); }}>
              <X className="size-4" /> {t("إلغاء الاختيار")}
            </Button>
          )}
          {onRemove && current && !file && (
            <Button type="button" variant="ghost" size="sm" onClick={onRemove}>
              <Trash2 className="size-4" /> {t("إزالة الصورة")}
            </Button>
          )}
        </div>
        {problem ? <p role="alert" className="text-xs text-destructive">{t(problem)}</p>
          : <p className="text-xs text-muted-foreground">
              {file ? pending ?? t("تُرفع الصورة مع حفظ الصنف.") : hint ?? t("JPEG أو PNG أو WebP حتى 5 ميجابايت. تظهر في نقطة البيع، وعلى كروت المنتجات في الموقع لو سمحت بصور المنتجات.")}
            </p>}
      </div>
    </div>
  );
}
