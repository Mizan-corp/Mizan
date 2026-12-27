import { useEffect, useState } from "react";
import { historyStart, type Stage, type StageHistory } from "@app/framework/stages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { RepairsClient, Ticket } from "../api";
import { currentKey, ticketStageName, updatedLabel } from "../ticketView";

/** A ticket's moves, newest first. One older than the stage history (v167) has no moves from before
 * it (sf7): it says where the ticket is and when the history starts, never that it hasn't moved. */
export default function TicketHistory({ ticket, stages, api }: { ticket: Ticket; stages: Stage[]; api: RepairsClient }) {
  const lang = useUILang();
  const [history, setHistory] = useState<StageHistory | "loading" | "error">("loading");
  useEffect(() => {
    let current = true;
    setHistory("loading");
    api.history(ticket.id).then((out) => current && setHistory(out), () => current && setHistory("error"));
    return () => { current = false; };
  }, [api, ticket.id, ticket.updated_at]);
  const name = (id: string) => ticketStageName(stages, id, lang);
  const moves = typeof history === "object" ? history.items : null;
  const startsOn = typeof history === "object" && history.older ? historyStart(history.since, lang, history.time_zone) : "";
  return (
    <div className="flex flex-col gap-1 text-sm">
      <h3 className="m-0 text-xs font-semibold text-muted-foreground">{t("سجل المراحل")}</h3>
      {history === "loading" && <p className="m-0 text-muted-foreground">{t("بنجيب السجل…")}</p>}
      {history === "error" && <p className="m-0 text-muted-foreground">{t("مقدرناش نجيب السجل.")}</p>}
      {moves && !moves.length && (startsOn ? (
        <p className="m-0 flex flex-col gap-0.5">
          <span className="font-medium">{t("دلوقتي:")} <bdi>{name(currentKey(ticket))}</bdi></span>
          <span className="text-xs text-muted-foreground">{tf("سجل المراحل بيبدأ من {date}", { date: startsOn })}</span>
        </p>
      ) : <p className="m-0 text-muted-foreground">{t("مفيش تحركات متسجلة لسه")}</p>)}
      {moves && moves.length > 0 && (
        <ol aria-label={t("سجل المراحل")} className="m-0 flex list-none flex-col gap-2 p-0">
          {moves.map((h, n) => (
            <li key={n} className="flex flex-col gap-0.5 border-s-2 border-border ps-3">
              <span className="font-medium" dir={lang === "en" ? "ltr" : "rtl"}>
                {h.from && <><bdi>{name(h.from)}</bdi>{lang === "en" ? " → " : " ← "}</>}
                <bdi>{name(h.to)}</bdi>
              </span>
              {h.internal_note && <span dir="auto">{h.internal_note}</span>}
              {h.public_note && <span dir="auto">{tf("اتقال للعميل: {note}", { note: h.public_note })}</span>}
              <span className="text-xs text-muted-foreground">
                {[h.user_name, h.at ? updatedLabel(h.at) : null].filter(Boolean).join(" · ")}
              </span>
            </li>
          ))}
        </ol>
      )}
      {moves && moves.length > 0 && startsOn && (
        <p className="m-0 mt-1 text-xs text-muted-foreground">{tf("سجل المراحل بيبدأ من {date}", { date: startsOn })}</p>
      )}
    </div>
  );
}
