// The list of guides, the newest change first (/guides).
import { useState } from "react";
import type { ReactNode } from "react";
import { BookOpen, CircleAlert, ExternalLink, Headset, Package, Plus, RefreshCw, TriangleAlert } from "lucide-react";
import { SearchField } from "@/components/app/shared";
import { Button, buttonVariants } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useDebounced } from "@/lib/useDebounced";
import { cn } from "@/lib/utils";
import Choices from "@app/components/Choices";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import "../guidesStrings";
import { type GuideCard, type Show, useGuides } from "../api";
import GuideState from "../components/GuideState";
import { dirOf, photoSrc, when } from "../lib";

const SEARCH_FROM = 10; // more guides than this, and the list has a search box

export default function GuidesPage() {
  const { t } = useErpText();
  const [show, setShow] = useState<Show>("all");
  const [typed, setTyped] = useState("");
  const list = useGuides(show, useDebounced(typed.trim(), 250));
  const { items, counts, address } = list.data ?? { items: [], counts: { all: 0, published: 0, drafts: 0 }, address: null };

  const add = (
    <TenantLink to="/guides/new" className={cn(buttonVariants(), "h-11 px-4 md:h-10")}><Plus aria-hidden />{t("دليل جديد")}</TenantLink>
  );
  return (
    <div className="flex max-w-[880px] flex-col gap-4">
      <header className="flex items-start gap-4 max-md:flex-col max-md:gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-semibold tracking-tight">{t("الأدلة")}</h1>
          <p className="max-w-[62ch] text-sm leading-relaxed text-pretty text-muted-foreground">{t("مقالات قصيرة على موقعك بتجاوب على سؤال الزبون، وفي آخرها خدمة أو منتج من عندك.")}</p>
          {address && (
            <a href={address} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-8 items-center gap-1.5 text-[13px] text-primary underline underline-offset-4 pointer-coarse:min-h-11">
              <ExternalLink className="size-3.5" aria-hidden />{t("صفحة الأدلة على موقعك")}
            </a>
          )}
        </div>
        {counts.all > 0 && <div className="shrink-0 max-md:w-full max-md:[&>a]:w-full">{add}</div>}
      </header>

      {list.isPending ? <Loading label={t("بنجيب الأدلة")} />
        : list.isError ? (
          <Notice icon={<CircleAlert className="size-7.5" aria-hidden />} title={t("معرفناش نجيب الأدلة")} text={t("اللي على موقعك زي ما هو. اتأكد من النت وجرّب تاني.")} alert>
            <Button variant="outline" className="h-10 px-4" onClick={() => void list.refetch()}><RefreshCw aria-hidden />{t("جرّب تاني")}</Button>
          </Notice>
        ) : !counts.all ? (
          <Notice icon={<BookOpen className="size-8" aria-hidden />} title={t("لسه مفيش أدلة")}
                  text={t("ابدأ بسؤال بيتسألك كتير، زي «اللابتوب بيسخن ليه؟»، وحط في آخره الخدمة أو المنتج اللي بيحلّه.")}>
            {add}
            <p className="mt-4 text-[13px] text-muted-foreground">{t("لحد ما تنشر أول واحد، موقعك مش هيبان فيه حاجة عن الأدلة.")}</p>
          </Notice>
        ) : (
          <>
            {(counts.all > SEARCH_FROM || (counts.published > 0 && counts.drafts > 0)) && (
              <div className="flex flex-wrap items-center gap-3">
                {counts.published > 0 && counts.drafts > 0 && (
                  <Choices label={t("اعرض")} picked={show} onPick={(next) => { if (next) setShow(next); }}
                           options={[{ id: "all", name: `${t("الكل")} ${counts.all}` }, { id: "published", name: `${t("على الموقع")} ${counts.published}` }, { id: "drafts", name: `${t("مسودات")} ${counts.drafts}` }]} />
                )}
                {counts.all > SEARCH_FROM && <SearchField value={typed} onChange={setTyped} placeholder={t("دوّر في الأدلة")} label={t("دوّر في الأدلة")} />}
              </div>
            )}
            {items.length ? (
              <ul className="overflow-hidden rounded-xl border border-border bg-card" aria-busy={list.isPlaceholderData}>
                {items.map((g) => <li key={g.id} className="border-t border-border first:border-t-0"><Row guide={g} /></li>)}
              </ul>
            ) : <p className="rounded-xl border border-border bg-card px-5 py-10 text-center text-sm text-muted-foreground">{t("مفيش دليل بالكلام ده")}</p>}
          </>
        )}
    </div>
  );
}

function Row({ guide }: { guide: GuideCard }) {
  const { t, named, lang } = useErpText();
  const title = named(guide.title, guide.title_en) || guide.title_en, src = photoSrc(guide.photo_url);
  return (
    <TenantLink to={`/guides/${guide.id}`} className="grid grid-cols-[6rem_minmax(0,1fr)] items-start gap-x-3.5 gap-y-0.5 px-4 py-3.5 hover:bg-secondary/50 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:grid-cols-[7rem_minmax(0,1fr)_auto] sm:items-center sm:gap-x-4.5 sm:px-5">
      <span className="grid aspect-video place-items-center overflow-hidden rounded-lg bg-secondary/60 text-muted-foreground max-sm:row-span-2">
        {src ? <img src={src} alt="" className="size-full object-cover" /> : <BookOpen className="size-5" aria-hidden />}
      </span>
      <span className="min-w-0">
        {title ? <span className="block text-[15px] leading-relaxed font-semibold break-words"><bdi lang={lang(title)} dir={dirOf(title)}>{title}</bdi></span>
          : <span className="block text-[15px] leading-relaxed font-semibold">{t("من غير عنوان")}</span>}
        <LeadsTo guide={guide} />
      </span>
      <span className="flex flex-wrap items-center gap-x-3 text-[13px] text-muted-foreground max-sm:col-start-2 sm:flex-col sm:items-end sm:gap-0.5">
        <GuideState published={guide.published} /><span>{when(guide.changed_at)}</span>
      </span>
    </TenantLink>
  );
}

/** The service or product at the guide's end, and a word when the website doesn't show it. */
function LeadsTo({ guide: { record, published } }: { guide: GuideCard }) {
  const { t, tf, named } = useErpText();
  if (!record) return <span className="block text-[13px] text-muted-foreground">{t("لسه من غير خدمة أو منتج")}</span>;
  const service = record.kind === "service", name = named(record.name, record.name_en);
  if (published && !record.on_site) return (
    <span className="flex items-start gap-1.5 text-[13px] leading-relaxed text-warning-ink">
      <TriangleAlert className="mt-0.75 size-3.5 shrink-0" aria-hidden />
      <span>{name ? tf(service ? "الخدمة اللي في آخره مش على الموقع: {name}" : "المنتج اللي في آخره مش على الموقع: {name}", { name })
        : t(service ? "الخدمة اللي في آخره مش على الموقع" : "المنتج اللي في آخره مش على الموقع")}</span>
    </span>
  );
  const Icon = service ? Headset : Package;
  return (
    <span className="flex items-start gap-1.5 text-[13px] leading-relaxed text-muted-foreground">
      <Icon className="mt-0.75 size-3.5 shrink-0" aria-hidden /><bdi dir={dirOf(name || t(service ? "خدمة" : "منتج"))}>{name || t(service ? "خدمة" : "منتج")}</bdi>
    </span>
  );
}

function Notice({ icon, title, text, alert, children }: { icon: ReactNode; title: string; text: string; alert?: boolean; children: ReactNode }) {
  return (
    <section role={alert ? "alert" : undefined} className="flex flex-col items-center rounded-xl border border-border bg-card px-6 py-11 text-center">
      <span className="mb-3.5 text-primary">{icon}</span>
      <h2 className="text-lg font-semibold">{title}</h2>
      <p className="mt-1 mb-4.5 max-w-[46ch] text-sm leading-relaxed text-pretty text-muted-foreground">{text}</p>
      {children}
    </section>
  );
}

function Loading({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="overflow-hidden rounded-xl border border-border bg-card">
      {["w-3/5", "w-1/2", "w-2/3", "w-3/5"].map((w, i) => (
        <div key={i} className="grid grid-cols-[6rem_minmax(0,1fr)] items-center gap-x-3.5 border-t border-border px-4 py-3.5 first:border-t-0 sm:grid-cols-[7rem_minmax(0,1fr)] sm:gap-x-4.5 sm:px-5">
          <Skeleton className="aspect-video rounded-lg" />
          <div className="grid gap-2.5"><Skeleton className={cn("h-4", w)} /><Skeleton className="h-3 w-2/5" /></div>
        </div>
      ))}
    </div>
  );
}
