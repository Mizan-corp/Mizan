// The services with a price that the till and the invoices don't have yet, put on sale together. One that may be a product
// the shop sells already is asked about here, once: the two are never joined by themselves.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import Choices from "@app/components/Choices";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useCurrencyCode } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { priceWords } from "../service";

type Named = { id: string; name: string; name_en: string | null; price: string };
export type Unsold = Named & { price_from: boolean; alike: Named[] };
/** None of the products that look like it: it goes on sale as a new one. */
const OTHER = "other";

export default function SellServices({ queryKey, onSaved }: { queryKey: readonly unknown[]; onSaved: () => void }) {
  const { t, tf, locale, named } = useErpText();
  const qc = useQueryClient();
  const currency = useCurrencyCode() ?? "EGP";
  const may = useAuth((s) => s.can("helpdesk:manage") && s.can("inventory"));
  const [said, setSaid] = useState<Record<string, string>>({});
  const unsold = useQuery({ queryKey, enabled: may, retry: false, queryFn: () => api.get<{ items: Unsold[] }>("/helpdesk/offerings/unsold") });
  const items = unsold.data?.items ?? [];
  const asked = items.filter((s) => s.alike.length), plain = items.filter((s) => !s.alike.length);
  const ready = [...plain, ...asked.filter((s) => said[s.id])];
  const save = useMutation({
    mutationFn: () => api.post<{ items: Unsold[] }>("/helpdesk/offerings/sell", {
      services: ready.map((s) => ({ id: s.id, same_as: said[s.id] && said[s.id] !== OTHER ? said[s.id] : null })),
    }),
    onSuccess: (left) => { qc.setQueryData(queryKey, left); setSaid({}); onSaved(); },
  });
  if (!items.length) return null;

  const words = (p: Named, from = false) => priceWords({ price_kind: from ? "starting_at" : "fixed", starting_amount: p.price, currency }, { t, tf }, locale);
  const taken = (id: string, by: string) => Object.entries(said).some(([service, item]) => item === id && service !== by);
  return (
    <section aria-labelledby="sell-services" className="space-y-4 rounded-2xl border border-primary/50 bg-card p-5">
      <div className="space-y-1">
        <h2 id="sell-services" className="text-lg font-bold">{t("خدمات لسه ما بتتباعش من ميزان")}</h2>
        <p className="text-sm text-muted-foreground">{t("ابدأ بيعها، وهتلاقيها في الكاشير والفواتير بالاسم والسعر اللي هنا. لما تغيّرهم هنا بيتغيّروا هناك.")}</p>
      </div>
      {asked.map((s) => {
        const pick = said[s.id] ?? null, same = s.alike.find((p) => p.id === pick), one = s.alike.length === 1;
        return (
          <div key={s.id} className="space-y-2 rounded-xl border border-border p-4">
            <p id={`same-${s.id}`}>
              <b className="font-bold"><bdi>{named(s.name, s.name_en)}</bdi></b> <span className="text-sm text-muted-foreground"><bdi>{words(s, s.price_from)}</bdi></span>
              <span className="mt-1 block">{one ? tf("عندك في المنتجات «{name}» بـ {price}. هي نفس الخدمة؟", { name: named(s.alike[0].name, s.alike[0].name_en), price: words(s.alike[0]) })
                : t("عندك في المنتجات كذا واحدة شبهها. أنهي فيهم نفس الخدمة؟")}</span>
            </p>
            <Choices labelledBy={`same-${s.id}`} picked={pick} onPick={(id) => setSaid(({ [s.id]: _, ...rest }) => (id ? { ...rest, [s.id]: id } : rest))}
              options={[...s.alike.map((p) => ({ id: p.id, disabled: taken(p.id, s.id), name: one ? t("أيوه، نفسها") : `${named(p.name, p.name_en)} · ${words(p)}` })),
                { id: OTHER, name: t(one ? "لأ، خدمة تانية" : "ولا واحدة") }]} />
            {same && <p role="status" className="text-sm text-muted-foreground">{tf("هتفضل صنف واحد، باسم وسعر الخدمة: {name}، {price}. الباركود والمبيعات اللي فاتت زي ما هم.", { name: named(s.name, s.name_en), price: words(s, s.price_from) })}</p>}
            {pick === OTHER && <p role="status" className="text-sm text-muted-foreground">{t("هيبقى عندك الاتنين في الكاشير، كل واحدة بسعرها.")}</p>}
          </div>
        );
      })}
      {plain.length > 0 && (
        <ul className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          {plain.map((s) => <li key={s.id}><bdi>{named(s.name, s.name_en)}</bdi> <span className="text-muted-foreground"><bdi>{words(s, s.price_from)}</bdi></span></li>)}
        </ul>
      )}
      {save.isError && <p role="alert" className="text-sm text-destructive-ink">{(save.error as Error).message}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <Button className="pointer-coarse:h-11" disabled={!ready.length || save.isPending} onClick={() => save.mutate()}>{t(save.isPending ? "جارٍ الحفظ..." : "ابدأ بيعها")}</Button>
        {ready.length < items.length && <p className="text-sm text-muted-foreground">{t("جاوب الأول على اللي فوق. اللي من غير إجابة بيفضل هنا.")}</p>}
      </div>
    </section>
  );
}
