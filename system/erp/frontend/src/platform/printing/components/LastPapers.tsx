import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { formatTime } from "@/lib/format";
import { Button, ErrorBox } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { type Choice, LAST, printApi } from "../api";

/** The last papers that came out here, each to print again. */
export function LastPapers({ choice, onAgain }: { choice: Choice; onAgain: () => void }) {
  const { t, tf } = useErpText();
  const qc = useQueryClient();
  const last = useQuery({ queryKey: [...LAST, choice.branch_id, ...choice.places], queryFn: () => printApi.last(choice) });
  const again = useMutation({ mutationFn: printApi.again, onSuccess: () => { onAgain(); void qc.invalidateQueries({ queryKey: LAST }); } });
  return (
    <>
      <h2 className="mb-2.5 text-[17px] font-semibold">{t("آخر ورق طلع")}</h2>
      {again.error && <ErrorBox message={again.error.message} />}
      {last.data?.length === 0 && <p className="text-muted-foreground">{t("لسه مفيش")}</p>}
      <ul className="-mx-4 lg:-mx-5">
        {last.data?.map((p) => (
          <li key={p.id} className="flex items-center gap-3 border-t border-border px-4 py-2.5 lg:px-5">
            <p className="min-w-0 flex-1">
              <strong className="block truncate"><bdi>{p.title}</bdi></strong>
              <small className="text-sm text-muted-foreground"><bdi className="num">{formatTime(p.printed_at)}</bdi>{choice.places.length > 1 && <> · <bdi>{p.place}</bdi></>}{p.times > 1 && ` · ${t("نسخة تانية")}`}</small>
            </p>
            <Button type="button" variant="outline" className="h-11 px-4" aria-label={tf("اطبع {name} تاني", { name: p.title })} disabled={again.isPending} onClick={() => again.mutate(p.id)}>{t("اطبعها تاني")}</Button>
          </li>
        ))}
      </ul>
    </>
  );
}
