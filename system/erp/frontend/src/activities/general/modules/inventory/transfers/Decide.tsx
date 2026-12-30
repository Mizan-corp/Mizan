// A manager's word on one product that didn't arrive as sent. A loss names who is responsible: whoever carried
// it is chosen already.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { newLocalId } from "@app/lib/offline";
import { unbroken } from "@app/lib/unbroken";
import { Box, TAP } from "../stocktake/parts";
import { decide, type EventKind, KEYS, type Line, type Responsible, TOUCHED, type Transfer } from "./api";
import { FIELD, InCount, Pick, useOnce } from "./parts";
import { useWords } from "./words";

export function Decide({ x, line, onClose }: { x: Transfer; line: Line; onClose: () => void }) {
  const { t, tf, name, place, apart, much, money } = useWords();
  const { toast } = useToast();
  const qc = useQueryClient();
  const extra = Number(line.extra) > 0, n = much(extra ? line.extra : line.on_the_way, line);
  const [how, setHow] = useState<EventKind>(extra ? "sent_more" : "found");
  const receiver = [...x.events].reverse().find((e) => e.kind === "part" || e.kind === "short" || e.kind === "received")?.by;
  const people = ([["carrier", x.carrier, "{who}، كانت معاه"], ["sender", x.sent_by, "{who}، بعت"], ["receiver", receiver, "{who}، استلم"]] as const).filter(([, who]) => who);
  const [who, setWho] = useState<Responsible>(people[0]?.[0] ?? "nobody");
  const [counted, setCounted] = useState<boolean>();
  const [note, setNote] = useState("");
  const [client] = useState(newLocalId);
  const at = how === "found" || how === "sent_more" ? line.counted_there_at : how === "stayed" ? line.counted_at_source_at : null;
  const run = useMutation({
    mutationFn: () => decide(x.id, { version: x.version, client_id: client, line_id: line.id, decision: how, responsible: how === "lost" ? who : null, in_count: at ? counted ?? null : null, note: note.trim() || null }),
    onSuccess: () => { for (const k of TOUCHED) void qc.invalidateQueries({ queryKey: [k] }); toast("success", t("القرار اتسجل باسمك.")); onClose(); },
    onError: (e: Error) => { toast("error", e.message); void qc.invalidateQueries({ queryKey: KEYS.one(x.id) }); },
  });
  const go = useOnce(run);
  const from = place(x.from_place), to = place(x.to_place), value = Number(line.value) > 0 && money(line.value!);
  const options: [EventKind, string, string][] = extra
    ? [["sent_more", tf("{place} بعت أكتر من المكتوب", { place: from }), tf("{n} يتنقلوا من رصيده لـ{place}.", { n, place: to })], ["miscounted", t("غلط في العد"), t("مفيش رصيد بيتغير.")]]
    : [["found", tf("وصل {place}", { place: to }), t("اتلقى بعد الاستلام. هيزيد في رصيده.")], ["stayed", tf("لسه في {place} أو رجع له", { place: from }), t("هيرجع لرصيده.")],
      ["lost", t("ضاع أو اتكسر"), value ? tf("{value} تتسجل خسارة، والقرار باسمك.", { value }) : t("تتسجل خسارة، والقرار باسمك.")]];
  return (
    <Box title={unbroken(tf(extra ? "زيادة {n} من {name}" : "ناقص {n} من {name}", { n, name: apart(name(line)) }))} onClose={onClose}
      foot={<Button className={cn(TAP, "flex-1")} disabled={run.isPending || (!!at && counted === undefined)} onClick={() => go()}>{t("سجّل القرار")}</Button>}>
      <div role="radiogroup" className="overflow-hidden rounded-lg border border-line">{options.map(([value_, label, hint]) => (
        <label key={value_} className={cn("flex min-h-16 cursor-pointer items-center gap-3 border-line px-4 py-3 [&+&]:border-t", how === value_ ? "bg-background" : "hover:bg-background")}>
          <input type="radio" name="how" className="size-5 shrink-0 accent-primary" checked={how === value_} onChange={() => { setHow(value_); setCounted(undefined); }} />
          <span className="min-w-0"><b className="block font-semibold">{label}</b><small className="block text-[13px] text-muted-foreground">{hint}</small></span>
        </label>
      ))}</div>
      {at && <div className="mt-3"><InCount at={at} answer={counted} onAnswer={setCounted} /></div>}
      {how === "lost" && <label className="mt-3 grid gap-1.5 font-medium"><span>{t("مين المسؤول؟")}</span><Pick value={who} onChange={(e) => setWho(e.target.value as Responsible)}>
        {people.map(([value_, person, label]) => <option key={value_} value={value_}>{tf(label, { who: person! })}</option>)}<option value="nobody">{t("محدش")}</option></Pick></label>}
      <label className="mt-3 grid gap-1.5 font-medium"><span>{t("ملاحظة")}</span><Input className={FIELD} autoComplete="off" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
    </Box>
  );
}
