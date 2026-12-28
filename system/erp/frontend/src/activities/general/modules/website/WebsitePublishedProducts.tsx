/**
 * The products the site shows, once: how many, their first names, and the way to choose them. Read-only
 * by design (user decision 2026-11-25): the switch is on the product itself, or in the Studio for a
 * workspace that hasn't the simple one.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ListState } from "@/components/app/shared";
import { Button, buttonVariants } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { cn } from "@/lib/utils";
import { useTenantNav } from "@app/lib/tenant";
import { createSimpleClient } from "@app/platform/site/simple/simpleApi";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import { LIVE, listStatus } from "./api";
import { openStudio } from "./studioLink";
import { named } from "./WebsiteOrders";
import { inLang } from "./websiteStrings";

type CardsPolicy = { products: string[]; show_price: boolean; show_image: boolean };
type Named = { id: string; name: string | null; name_en?: string | null };
type Choices = {
  products: {
    items: Named[];
    /** Chosen ones the list above doesn't hold: stopped, deleted, or past its first 200. */
    unavailable?: (Named & { reason: "inactive" | "missing" | "unlisted" })[];
  };
};

/** How many names show before «شوف الكل». */
const FIRST = 8;

async function getJson<T>(apiBase: string, path: string): Promise<T> {
  const res = await fetch(`${apiBase}${path}`, { credentials: "include" });
  if (!res.ok) throw new Error(`request failed: ${res.status}`);
  return (await res.json()) as T;
}

export default function WebsitePublishedProducts({ apiBase }: { apiBase: string }) {
  const lang = useUILang();
  const { tenantTo } = useTenantNav();
  const [all, setAll] = useState(false);
  const query = useQuery({
    queryKey: ["website", "published-products"],
    queryFn: async () => {
      const [cards, choices, simple] = await Promise.all([
        getJson<{ value: CardsPolicy }>(apiBase, "/site/module-settings/inventory/cards"),
        getJson<Choices>(apiBase, "/site/module-settings/inventory/choices"),
        createSimpleClient({ baseUrl: apiBase }).state().catch(() => null),
      ]);
      return { policy: cards.value, products: choices.products, simple: !!simple?.enabled };
    },
    ...LIVE,
    refetchOnWindowFocus: true,
  });
  const data = query.data;
  const known = new Map<string, Named>([...(data?.products.items ?? []), ...(data?.products.unavailable ?? [])].map((p) => [p.id, p]));
  const gone = new Set((data?.products.unavailable ?? []).filter((p) => p.reason !== "unlisted").map((p) => p.id));
  const label = (p: Named) => named(p.name ?? "", p.name_en, lang);
  const shown = (data?.policy.products ?? []).filter((id) => !gone.has(id));
  const names = shown.flatMap((id) => known.get(id)?.name ? [known.get(id)!] : []);
  const stopped = (data?.products.unavailable ?? []).filter((p) => p.reason === "inactive" && p.name);
  const visible = all ? names : names.slice(0, FIRST);

  const status = listStatus(query);
  const choose = "h-11 px-4 md:h-9 md:px-3";
  const button = data && (data.simple ? (
    <Link to={tenantTo("/inventory")} className={cn(buttonVariants({ variant: "outline" }), choose)}>{t("اختار المنتجات")}</Link>
  ) : (
    <Button type="button" variant="outline" className={choose} onClick={() => openStudio()}>{t("اختار المنتجات")}</Button>
  ));

  return (
    <section aria-labelledby="website-products-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 id="website-products-title" className="text-lg font-semibold">{t("المنتجات اللي على موقعك")}</h2>
          {data && shown.length > 0 && (
            <p className="m-0 text-sm text-muted-foreground">
              {inLang(tf("{n} منتج", { n: shown.length }), shown.length === 1 ? "1 product" : `${shown.length} products`)}
              {" · "}{t(data.policy.show_price ? "السعر ظاهر" : "السعر مخفي")}
              {" · "}{t(data.policy.show_image ? "الصورة ظاهرة" : "الصورة مخفية")}
            </p>
          )}
        </div>
        {shown.length > 0 && button}
      </div>
      {status === "loading" ? <Skeleton className="h-9 w-full" aria-busy="true" /> : <ListState
        status={status}
        isEmpty={!!data && shown.length === 0}
        onRetry={() => void query.refetch()}
        emptyTitle={t("لسه مفيش منتجات على موقعك")}
        emptyDescription={t(data?.simple
          ? "شغّل «يظهر في الموقع» على المنتجات اللي عايز الناس تشوفها."
          : "اختار من الاستوديو المنتجات اللي عايز الناس تشوفها.")}
        emptyAction={button}
      >
        <ul className="website-published-products">
          {visible.map((p) => <li key={p.id} dir="auto">{label(p)}</li>)}
          {names.length > FIRST && (
            <li className="website-published-more">
              <button type="button" aria-expanded={all} onClick={() => setAll(!all)}>
                {all ? t("اعرض أقل") : tf("شوف الكل ({n})", { n: names.length })}
              </button>
            </li>
          )}
        </ul>
      </ListState>}
      {stopped.length > 0 && (
        <p className="m-0 text-sm text-muted-foreground">
          {t("متوقّفة عن البيع، فمش ظاهرة على الموقع:")} {stopped.map((p, i) => <span key={p.id}>{i > 0 && inLang("، ", ", ")}<bdi>{label(p)}</bdi></span>)}
        </p>
      )}
    </section>
  );
}
