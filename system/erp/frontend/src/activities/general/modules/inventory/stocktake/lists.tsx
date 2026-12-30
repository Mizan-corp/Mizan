// The two lists a count ends in: what he has (counted for the first time, with nothing to compare), and
// what changed. The review shows them live and opens a product; the record shows them as approved.
import { Fragment, type ReactNode, useState } from "react";
import { Button } from "@/components/kit/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/kit/table";
import { formatTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Line } from "./api";
import { Num, PAD, ROW, Signed, SignedMoney, TAP } from "./parts";
import { num, useWords } from "./words";

const ROWS = 8;
const CELL = "px-3 py-2.5 first:ps-5 last:pe-5";
const END = "text-end whitespace-nowrap tabular-nums";
const ITEM = "flex min-h-16 w-full items-center gap-3 px-4 py-2.5 text-start";

function useSome<T>(rows: T[], few: number) {
  const { tf } = useWords();
  const [all, setAll] = useState(false);
  const shown = all || rows.length <= few + 2 ? rows : rows.slice(0, few);
  const more = shown.length < rows.length && <div className={cn(PAD, "border-t border-line")}><Button variant="outline" className={TAP} onClick={() => setAll(true)}>{tf("شوف الـ{n} كلهم", { n: num(rows.length) })}</Button></div>;
  return { shown, more };
}

const Open = ({ line, onOpen, className, children }: { line: Line; onOpen?: (l: Line) => void; className?: string; children: ReactNode }) =>
  onOpen ? <button type="button" className={cn(className, "hover:bg-background")} onClick={() => onOpen(line)}>{children}</button> : <div className={className}>{children}</div>;

export function Haves({ lines, onOpen }: { lines: Line[]; onOpen?: (l: Line) => void }) {
  const { t, tf, name, money, unit, lang } = useWords();
  const { shown, more } = useSome(lines, ROWS);
  const cost = (l: Line) => (Number(l.unit_cost) ? money(l.unit_cost) : null);
  return (
    <>
      <ul className="md:hidden">{shown.map((l) => (
        <li key={l.product_id} className={ROW}><Open line={l} onOpen={onOpen} className={ITEM}>
          <span className="min-w-0 flex-1"><b className="block font-semibold [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</b><small className="block text-[13px] text-muted-foreground">{cost(l) ? tf("التكلفة {cost}", { cost: cost(l)! }) : t("من غير تكلفة لسه")}</small><Coming line={l} /></span>
          <span className="shrink-0 text-end"><b className="block font-semibold"><Num>{l.on_hand}</Num> <bdi className="text-[13px] font-normal text-muted-foreground">{unit(l)}</bdi></b>{cost(l) && <small className="block text-[13px] text-muted-foreground">{money(l.value)}</small>}</span>
        </Open></li>
      ))}</ul>
      <div className="hidden overflow-x-auto md:block"><Table>
        <TableHeader><TableRow><TableHead className={CELL}>{t("الصنف")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("العدد")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("التكلفة")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("الإجمالي")}</TableHead></TableRow></TableHeader>
        <TableBody>{shown.map((l) => (
          <TableRow key={l.product_id}>
            <TableCell className={cn(CELL, "whitespace-normal")}><Name line={l} onOpen={onOpen} /><Coming line={l} /></TableCell>
            <TableCell className={cn(CELL, END)}><b className="font-semibold"><Num>{l.on_hand}</Num></b> <bdi className="text-muted-foreground">{unit(l)}</bdi></TableCell>
            <TableCell className={cn(CELL, END)}>{cost(l) ?? <span className="text-muted-foreground">{t("من غير تكلفة لسه")}</span>}</TableCell>
            <TableCell className={cn(CELL, END)}>{cost(l) && money(l.value)}</TableCell>
          </TableRow>
        ))}</TableBody>
      </Table></div>
      {more}
    </>
  );
}

/** Goods of a transfer that were counted, or may have been: they are no surplus. */
export function Coming({ line: l, className }: { line: Line; className?: string }) {
  const { tf } = useWords();
  return <>{l.coming.map((c) => (
    <small key={`${c.transfer_id}${c.received}`} className={cn("block text-[13px] leading-relaxed text-warning-ink", className)}>{tf(
      c.received ? (l.first ? "{n} من تحويل {number} كانوا في العد." : "{n} من تحويل {number} كانوا في العد، فمش زيادة.")
        : l.first ? "{n} في تحويل {number} لسه ما دخلوش الرصيد." : "{n} في تحويل {number} لسه ما دخلوش الرصيد. لو اتعدّوا، يبقوا مش زيادة.", { n: num(c.qty), number: c.number })}</small>
  ))}</>;
}

function Name({ line, onOpen }: { line: Line; onOpen?: (l: Line) => void }) {
  const { name, lang } = useWords();
  return onOpen ? <button type="button" className="text-start font-medium underline-offset-4 [overflow-wrap:anywhere] hover:underline" lang={lang(name(line))} onClick={() => onOpen(line)}>{name(line)}</button>
    : <span className="font-medium [overflow-wrap:anywhere]" lang={lang(name(line))}>{name(line)}</span>;
}

export function Changes({ lines, who, onOpen, onRecount }: { lines: Line[]; who?: (user: string) => string; onOpen?: (l: Line) => void; onRecount?: (l: Line) => void }) {
  const { t, tf, name, names, unit, lang } = useWords();
  const { shown, more } = useSome(lines, 30);
  const tone = (l: Line) => (Number(l.difference) < 0 ? "text-destructive-ink" : "text-success-ink");
  const right = (l: Line) => Number(l.to_opening) > 0 && Number(l.to_opening) === Math.abs(Number(l.difference));
  const all = lines.every(right), some = lines.some((l) => Number(l.to_opening) > 0);
  const why = (l: Line) => [l.status === "none_left" && t("مفيش منه"), !all && Number(l.to_opening) > 0 && (right(l) ? t("بيظبط رصيد أول المدة") : tf("{n} منهم بيظبطوا رصيد أول المدة", { n: num(l.to_opening) })), Object.keys(l.by_person).length > 1 && t("عدّه اتنين"), l.sold_soon_after && t("اتباع منه بعد العد على طول")].filter(Boolean).join(" · ");
  return (
    <>
      {some && <p className={cn(PAD, "border-b border-line text-[14px] leading-relaxed")}>{t(all ? "أول جرد للأصناف دي، فالفرق بيظبط رصيد أول المدة ومش داخل في الأرباح." : "اللي بيظبط رصيد أول المدة مش داخل في الأرباح: دي أول مرة الصنف يتجرد.")}</p>}
      <ul className="md:hidden">{shown.map((l) => (
        <li key={l.product_id} className={ROW}><Open line={l} onOpen={onOpen} className={ITEM}>
          <span className="min-w-0 flex-1"><b className="block font-semibold [overflow-wrap:anywhere]" lang={lang(name(l))}>{name(l)}</b>
            <small className="block text-[13px] text-muted-foreground">{tf("عدّيتوا {n}، والمفروض {expected}", { n: num(l.counted), expected: num(l.expected ?? 0) })}</small>{why(l) && <small className="block text-[13px]">{why(l)}</small>}<Coming line={l} /></span>
          <span className="shrink-0 text-end"><b className={cn("block font-semibold", tone(l))}><Signed value={l.difference ?? 0} /> <bdi className="text-[13px] font-normal">{unit(l)}</bdi></b><small className="block text-[13px] text-muted-foreground"><SignedMoney value={l.value} /></small></span>
        </Open></li>
      ))}</ul>
      <div className="hidden overflow-x-auto md:block"><Table>
        <TableHeader><TableRow><TableHead className={CELL}>{t("الصنف")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("العدد")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("المفروض وقت العد")}</TableHead>
          <TableHead className={cn(CELL, "text-end")}>{t("الفرق")}</TableHead><TableHead className={cn(CELL, "text-end")}>{t("القيمة")}</TableHead>{who && <TableHead className={CELL}>{t("عدّه")}</TableHead>}{onRecount && <TableHead className={CELL}><span className="sr-only">{t("عِدّه تاني")}</span></TableHead>}</TableRow></TableHeader>
        <TableBody>{shown.map((l) => (<Fragment key={l.product_id}>
          <TableRow className={cn(l.coming.length > 0 && "border-0")}>
            <TableCell className={cn(CELL, "whitespace-normal")}><Name line={l} onOpen={onOpen} />{why(l) && <small className="block text-[13px] text-muted-foreground">{why(l)}</small>}</TableCell>
            <TableCell className={cn(CELL, END)}><Num>{l.counted}</Num></TableCell><TableCell className={cn(CELL, END)}><Num>{l.expected ?? 0}</Num></TableCell>
            <TableCell className={cn(CELL, END, tone(l))}><b className="font-semibold"><Signed value={l.difference ?? 0} /></b> <bdi>{unit(l)}</bdi></TableCell><TableCell className={cn(CELL, END)}><SignedMoney value={l.value} /></TableCell>
            {who && <TableCell className={cn(CELL, "whitespace-normal")}>{names(Object.keys(l.by_person).map(who))}{l.last_at && <small className="block text-[13px] text-muted-foreground">{formatTime(l.last_at)}</small>}</TableCell>}
            {onRecount && <TableCell className={cn(CELL, "text-end")}>{l.status !== "none_left" && <Button variant="outline" size="sm" className="h-9" onClick={() => onRecount(l)}>{t("عِدّه تاني")}</Button>}</TableCell>}
          </TableRow>
          {l.coming.length > 0 && <TableRow><TableCell colSpan={5 + Number(!!who) + Number(!!onRecount)} className="whitespace-normal px-5 pb-2.5 pt-0"><Coming line={l} /></TableCell></TableRow>}
        </Fragment>))}</TableBody>
      </Table></div>
      {more}
    </>
  );
}
