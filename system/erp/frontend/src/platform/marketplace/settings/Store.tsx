// The add-ons and looks developers made and Mizan's team reviewed (ADR-007 milestone 2, #105). Installing one asks
// what installing from a file does.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Blocks, Loader2, Palette, Search } from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useToast } from "@/components/ui";
import { api, fetchMediaUrl } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { Editor } from "@app/framework/settings/Editor";
import { Ways } from "@app/framework/settings/Paper";
import { FIELD, HELP, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { PackageReview, type Summary } from "@app/platform/community/components/PackageReview";
import { ThemePicture } from "@app/platform/themes/components/ThemePicture";
import "../marketplaceStrings";

type Kind = "community" | "theme";
interface Listing {
  id: string; kind: Kind; name: string; name_en: string | null; description: string | null; version: string; installs: number; developer: string;
  installed_version: string | null; icon_image: string | null; screenshots: string[];
}
interface Look { description: string; developer: string; version: string; swatches: string[]; radius?: string }

const SHOPS = ["محل واحد مركّبها", "محلين مركّبينها", "{n} محلات مركّبينها", "{n} محل مركّبينها"];

/** A picture from the reviewed package. It loads with the session, which a plain <img src> wouldn't send; nothing when it fails. */
function Media({ path, alt, className }: { path: string; alt: string; className?: string }) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let gone = false, made: string | null = null;
    fetchMediaUrl(path).then((u) => { if (gone) return URL.revokeObjectURL(u); made = u; setUrl(u); }).catch(() => undefined);
    return () => { gone = true; if (made) URL.revokeObjectURL(made); };
  }, [path]);
  return url ? <img src={url} alt={alt} className={className} loading="lazy" /> : null;
}

export default function Store() {
  const { t, en, named } = useErpText();
  const can = useAuth((s) => s.can);
  const allowed = can("community.manage") || can("themes.manage");
  const [kind, setKind] = useState<Kind | "">("");
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState<Listing | null>(null);
  const wanted = search.trim();
  const list = useQuery({ queryKey: ["store", kind, wanted], queryFn: () => api.get<{ items: Listing[] }>("/modules/store", { kind: kind || undefined, q: wanted || undefined }), enabled: allowed });
  const items = list.data?.items ?? [];
  // A store with nothing in it yet isn't shown at all.
  if (!allowed || (!kind && !wanted && !list.isError && !items.length)) return null;
  const shops = (n: number) => (en ? `${n} ${n === 1 ? "shop has" : "shops have"} it` : SHOPS[countForm(n)].replace("{n}", String(n)));
  return (
    <section aria-labelledby="add-on-store" className={cn(PANEL, "max-w-[47.5rem]")}>
      <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 border-b border-border px-4 py-3.5 sm:px-5">
        <div><h2 id="add-on-store" className="text-base font-semibold">{t("متجر الإضافات")}</h2><p className={HELP}>{t("من مطورين، وفريق ميزان راجعها.")}</p></div>
        <Ways label={t("النوع")} value={kind} onChange={setKind} ways={[{ value: "", label: t("الكل") }, { value: "community", label: named("إضافات", "Add-ons") }, { value: "theme", label: t("أشكال") }]} />
        <div className="relative w-full">
          <Search className="pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <input type="search" value={search} onChange={(e) => setSearch(e.target.value)} placeholder={t("دوّر في المتجر")} aria-label={t("دوّر في المتجر")} className={cn(FIELD, "h-11 ps-10 md:h-10")} />
        </div>
      </div>
      {list.isPending ? <div className={ROW}><Skeleton className="h-16 w-full" role="status" aria-label={t("جاري التحميل")} /></div> : list.isError ? (
        <div role="alert" className={cn(ROW, "flex flex-wrap items-center justify-between gap-3")}>{t("المتجر ماتحمّلش.")}<Button variant="outline" className="h-11 bg-card md:h-10" onClick={() => void list.refetch()}>{t("جرّب تاني")}</Button></div>
      ) : !items.length ? <p role="status" className={cn(ROW, "text-muted-foreground")}>{t(wanted ? "مفيش حاجة بالاسم ده." : "مفيش حاجة من النوع ده لسه.")}</p> : items.map((x) => {
        const Icon = x.kind === "theme" ? Palette : Blocks;
        return (
          <button key={x.id} type="button" onClick={() => setOpen(x)}
            className={cn(ROW, "flex w-full items-start gap-3.5 text-start transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring")}>
            {x.icon_image ? <Media path={x.icon_image} alt="" className="size-8 shrink-0 rounded-lg border border-border object-cover" /> : <Icon className="mt-0.5 size-5 shrink-0 text-muted-foreground" aria-hidden />}
            <span className="min-w-0 flex-1">
              <span className="block font-medium"><bdi>{named(x.name, x.name_en)}</bdi></span>
              {x.description && <span className={cn(HELP, "line-clamp-2")}>{x.description}</span>}
              <span className={cn(HELP, "block")}><bdi>{x.developer}</bdi>{x.installs > 0 && ` · ${shops(x.installs)}`}</span>
            </span>
            {x.installed_version && <Badge variant={x.installed_version === x.version ? "success" : "warning"}>{t(x.installed_version === x.version ? "عندك" : "ليها تحديث")}</Badge>}
          </button>
        );
      })}
      <Editor open={!!open} onClose={() => setOpen(null)} title={open ? named(open.name, open.name_en) : ""}>{open && <Item id={open.id} onClose={() => setOpen(null)} />}</Editor>
    </section>
  );
}

function Item({ id, onClose }: { id: string; onClose: () => void }) {
  const { t, tf, named } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [agreed, setAgreed] = useState(false);
  const q = useQuery({ queryKey: ["store-item", id], queryFn: () => api.get<{ item: Listing; detail: Summary | Look }>(`/modules/store/${encodeURIComponent(id)}`) });
  const install = useMutation({
    mutationFn: (scopes: string[]) => api.post(`/modules/store/${encodeURIComponent(id)}/install`, { approved_scopes: scopes }),
    onSuccess: () => {
      const { item } = q.data!;
      toast("success", tf(item.kind === "theme" ? "«{name}» اتركّب. اختاره من «الشكل وصفحة الدخول»." : "«{name}» اتركّبت", { name: named(item.name, item.name_en) }));
      void qc.invalidateQueries();
      onClose();
    },
    onError: (e) => toast("error", (e as Error).message || t("ماتمّتش. جرّب تاني.")),
  });
  if (q.isPending) return <Skeleton className="h-40 w-full" role="status" aria-label={t("جاري التحميل")} />;
  if (q.isError) return <p role="alert" className="text-sm">{(q.error as Error).message || t("المتجر ماتحمّلش.")} <Button variant="link" className="h-11 px-1 underline md:h-9" onClick={() => void q.refetch()}>{t("جرّب تاني")}</Button></p>;
  const { item, detail } = q.data, theme = item.kind === "theme", name = named(item.name, item.name_en);
  const has = item.installed_version === item.version;
  return (
    <div className="space-y-4 text-sm">
      {item.screenshots.length > 0 && (
        <div className="flex gap-2 overflow-x-auto pb-1">
          {item.screenshots.map((s) => <Media key={s} path={s} alt={tf("صورة من «{name}»", { name })} className="h-36 shrink-0 rounded-lg border border-border object-cover" />)}
        </div>
      )}
      {theme ? (
        <>
          <ThemePicture swatches={(detail as Look).swatches} radius={(detail as Look).radius} />
          <p className="text-muted-foreground">{tf("من {who} · الإصدار {version}", { who: item.developer, version: item.version })}</p>
          {(detail as Look).description && <p>{(detail as Look).description}</p>}
          <p>{t("ألوان وخطوط بس. شكل المحل مش هيتغيّر غير لما تختاره.")}</p>
        </>
      ) : <PackageReview summary={detail as Summary} agreed={agreed} onAgree={setAgreed} />}
      <div className="flex gap-2">
        <Button className="h-11 md:h-10" disabled={has || install.isPending || (!theme && !agreed)} onClick={() => install.mutate(theme ? [] : (detail as Summary).scopes.map((s) => s.id))}>
          {install.isPending && <Loader2 className="size-4 animate-spin" aria-hidden />}{t(has ? "عندك" : item.installed_version ? "حدّثها" : "ركّبها")}
        </Button>
        <Button variant="ghost" className="h-11 md:h-10" onClick={onClose}>{t("إلغاء")}</Button>
      </div>
    </div>
  );
}
