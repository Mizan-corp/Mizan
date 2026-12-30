import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";
import { Button } from "@/components/ui";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { LATE, type LatePaper, printApi } from "../api";
import "../printingStrings";

const AGO = ["من دقيقة", "من دقيقتين", "من {n} دقايق", "من {n} دقيقة"];

/** Over any screen: a paper that didn't come out, told to whoever sent it, and to whoever manages the branch when nobody answers. A shop
 * that prints nothing this way is asked about once, when it opens. */
export function LatePapers() {
  const { t, tf } = useErpText();
  const qc = useQueryClient();
  const signedIn = useAuth((s) => !!s.token);
  const late = useQuery({
    queryKey: LATE, queryFn: printApi.late, enabled: signedIn, retry: false,
    refetchInterval: ({ state: { data } }) => (data?.coming || data?.papers?.length ? 20_000 : data?.watch ? 60_000 : false),
  });
  const told = useMutation({ mutationFn: printApi.known, onSettled: () => qc.invalidateQueries({ queryKey: LATE }) });

  const places = new Map<string, LatePaper[]>();
  for (const p of late.data?.papers ?? []) places.set(p.place, [...(places.get(p.place) ?? []), p]);
  if (!places.size) return null;
  return (
    <div className="no-print sticky top-0 z-40">
      {[...places].map(([place, papers]) => {
        const minutes = Math.max(1, Math.floor((Date.now() - Math.min(...papers.map((p) => +new Date(p.sent_at)))) / 60_000));
        const names = papers.map((p) => p.title).join(t("، "));
        return (
          <div key={place} role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2.5 border-b border-warning/40 bg-[color-mix(in_srgb,var(--warning)_15%,var(--card))] px-4 py-2.5 text-warning-ink md:px-5">
            <p className="flex-[1_1_200px]">
              <strong className="block">{tf(papers.length > 1 ? "ورق {names} ما طلعش في {place}" : "ورقة {names} ما طلعتش في {place}", { names, place })}</strong>
              <span className="text-sm">
                {tf(AGO[countForm(minutes)], { n: minutes })}. {t(papers.every((p) => p.station === "none") ? "قولهم بنفسك: مفيش جهاز بيطبع هناك لسه." : papers.length > 1 ? "قولهم بنفسك، والورق هيطلع أول ما الطابعة ترجع." : "قولهم بنفسك، والورقة هتطلع أول ما الطابعة ترجع.")}
              </span>
            </p>
            <Button type="button" variant="outline" className="h-11 shrink-0 px-5 text-foreground" disabled={told.isPending} onClick={() => told.mutate(papers.map((p) => p.id))}>{t("قلتلهم")}</Button>
          </div>
        );
      })}
    </div>
  );
}
