/**
 * «عنوان الصفحة»: the product's own public address on the website (`products.slug`,
 * /product/<slug>).
 *
 * A product without one is addressed by its name, so its page address follows the name
 * when the product is renamed. A typed address is stored on the product and stays when the
 * name changes. Under the field the form shows the full address the page answers on, the
 * address as the server will save it, and the server's own refusal (no letter or digit
 * left, or another product's address), all from GET /products/public-address, which applies
 * the save's rules, so the owner sees the problem before saving.
 */
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Button, Input } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import "../inventoryStrings";
import { publicAddressKey } from "@activities/general/modules/inventory/lib";

export interface PublicAddress {
  /** https://<host>/site/<site>/product/, or null when this deployment has no public site. */
  base: string | null;
  /** The address as it will be saved (or the name's address when none is typed). */
  slug: string | null;
  /** No address typed: the page is addressed by the product's name. */
  from_name: boolean;
  error: string | null;
}

export const PUBLIC_ADDRESS_KEY = "product-public-address";

function useSettled<T>(value: T, delay = 300): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(id);
  }, [value, delay]);
  return settled;
}

export function ProductAddressField({ id, value, onChange, name, productId, savedName, savedSlug }: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  /** The name as typed in the form now. */
  name: string;
  productId?: string | null;
  /** The product as stored, when editing one. */
  savedName?: string | null;
  savedSlug?: string | null;
}) {
  const { t, en } = useErpText();
  const slug = useSettled(value.trim());
  const typedName = useSettled(name.trim());
  const address = useQuery({
    queryKey: [PUBLIC_ADDRESS_KEY, slug, slug ? "" : typedName, productId ?? null],
    queryFn: () => api.get<PublicAddress>("/products/public-address", {
      slug: slug || undefined, name: slug ? undefined : typedName || undefined, product_id: productId || undefined,
    }),
    staleTime: 30_000,
  });
  const d = address.data;
  // A stored product addressed by its name, being renamed: its page would move. Offer to keep
  // the address it has now instead of letting the rename change it silently.
  const current = !savedSlug && savedName ? publicAddressKey(savedName) : "";
  const moving = !!productId && !!current && !value.trim() && publicAddressKey(name) !== current;

  return (
    <div>
      {/* The placeholder is an example, said so in the screen's language and, in Arabic, laid out
          right to left while it shows; what the owner types is an address and reads left to right. */}
      <Input id={id} className={en ? "num" : "num placeholder-shown:[direction:rtl]"} dir="ltr" placeholder={t("مثال: dell-latitude-5490")} value={value}
             aria-invalid={!!d?.error} aria-describedby={`${id}-hint`}
             onChange={(e) => onChange(e.target.value)} />
      <div id={`${id}-hint`} className="mt-1.5 flex flex-col gap-1 text-xs text-muted-foreground">
        {d?.error ? (
          <p role="alert" className="text-destructive">{d.error}</p>
        ) : d?.slug ? (
          <div>
            <p>{d.base ? t("عنوان الصفحة على الموقع:") : t("آخر عنوان الصفحة على الموقع:")}</p>
            {/* The address is a URL: it reads left to right on its own line, isolated from
                the Arabic sentence around it. The product's own segment is isolated again,
                so an Arabic address reads in its own order instead of being shuffled into
                the Latin part of the URL. */}
            <bdi dir="ltr" data-testid="product-address-url"
                 className="num block break-all text-left text-foreground">
              {d.base ?? "/product/"}<bdi>{d.slug}</bdi>
            </bdi>
          </div>
        ) : null}
        {d && !d.error && !d.from_name && d.slug && d.slug !== value.trim() && (
          <p>{t("يُحفظ بهذا الشكل:")} <bdi dir="ltr" className="num">{d.slug}</bdi></p>
        )}
        {d && !d.error && d.from_name && !moving && (
          <p>{t("بدون عنوان يُبنى العنوان من اسم الصنف ويتغيّر إذا تغيّر الاسم. اكتب عنوانًا ليثبت.")}</p>
        )}
        {moving && (
          <div className="flex flex-wrap items-center gap-2">
            <span>{t("تغيير الاسم سيغيّر عنوان صفحة الصنف الحالي")} (<bdi dir="ltr" className="num">{current}</bdi>).</span>
            <Button type="button" size="sm" variant="outline" onClick={() => onChange(current)}>{t("الاحتفاظ بالعنوان الحالي")}</Button>
          </div>
        )}
      </div>
    </div>
  );
}
