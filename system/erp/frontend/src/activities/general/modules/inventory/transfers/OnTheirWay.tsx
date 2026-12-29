// Before a branch is counted: goods on their way to it. Received first, or left out of the count, they are never
// counted twice.
import { ArrowLeftRight } from "lucide-react";
import { useAuth } from "@/stores/auth";
import { GoTo, Panel } from "../stocktake/parts";
import { HOME, SEE, useOpen } from "./api";
import { Card } from "./parts";
import { useWords } from "./words";

export function OnTheirWay({ branch }: { branch: string | null }) {
  const { t, tf, items, place } = useWords();
  const sees = useAuth((s) => s.can)(SEE);
  const coming = useOpen(sees).data?.items.filter((r) => r.to_place.id === branch && (r.status === "sent" || r.status === "partly")) ?? [];
  if (!coming.length) return null;
  return (
    <Panel tone="ask" title={<><ArrowLeftRight className="size-5" aria-hidden />{t("فيه بضاعة جاية للفرع ده")}</>}>
      <ul>{coming.map((r) => (
        <Card key={r.id} title={<b className="font-semibold">{tf("{items} من {place}", { items: items(r.missing), place: place(r.from_place) })}</b>} text={t("لو وصلت، استلمها الأول. لو لسه، ما تعدّهاش.")}>
          {r.may.receive && <GoTo to={`${HOME}/${r.id}/receive`}>{t("استلمها")}</GoTo>}
        </Card>
      ))}</ul>
    </Panel>
  );
}
