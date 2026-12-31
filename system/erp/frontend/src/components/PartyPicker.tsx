// A customer or a supplier in a form, found by name or number: the server looks, so the last of thousands is as near as
// the first. A list to choose from stopped at what the server sends at once, and the rest couldn't be chosen at all.
import { useEffect, useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { Input, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

addErpStrings({
  "اكتب الاسم أو الرقم": "Type a name or a number",
  "محدش بالاسم أو الرقم ده.": "Nobody has that name or number.",
  "فيه غيرهم. اكتب الاسم أو الرقم.": "There are more. Type a name or a number.",
});

const SHOWN = 8;
export type PartyKind = "customer" | "supplier";
export interface Party { id: string; name: string; phone?: string | null }

export const findParties = (kind: PartyKind, search: string, limit: number): Promise<Party[]> => kind === "customer"
  ? api.get<Party[]>("/customers", { search, limit })
  : api.get<{ items: Party[] }>("/suppliers", { search, page_size: limit }).then((page) => page.items);

type Choice = { key: string; words: string; phone?: string | null; /** Not one of them: nobody, or a new one. */ aside?: boolean; pick: () => void };

export function PartyPicker({ id, kind, picked, onPick, nobody, add }: {
  id: string; kind: PartyKind; picked: { id: string; name: string } | null; onPick: (party: Party | null) => void;
  /** What leaving it empty is called, where it may be empty: «من غير عميل». */
  nobody?: string;
  /** Somebody who isn't there yet: its words, and what was typed so far. */
  add?: { words: string; run: (typed: string) => void };
}) {
  const { t, lang } = useErpText();
  const list = useId();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const [at, setAt] = useState(-1);
  useEffect(() => {
    const wait = setTimeout(() => setQ(typed.trim()), typed.trim() ? 250 : 0);
    return () => clearTimeout(wait);
  }, [typed]);
  // One more than is shown says whether there are others.
  const found = useQuery({ queryKey: ["party-picker", kind, q], queryFn: () => findParties(kind, q, SHOWN + 1), enabled: open });
  const waiting = q !== typed.trim() || found.isPending;
  const close = () => { setOpen(false); setTyped(""); setAt(-1); };
  const parties = waiting ? [] : (found.data ?? []).slice(0, SHOWN);
  const choices: Choice[] = [
    ...(nobody && picked && !typed.trim() ? [{ key: "nobody", words: nobody, aside: true, pick: () => onPick(null) }] : []),
    ...parties.map((p) => ({ key: p.id, words: p.name, phone: p.phone, pick: () => onPick(p) })),
    ...(add ? [{ key: "add", words: add.words, aside: true, pick: () => add.run(typed.trim()) }] : []),
  ];
  const type = (value: string) => { setTyped(value); setOpen(true); setAt(-1); };
  const choose = (choice: Choice) => { choice.pick(); close(); };
  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute start-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" aria-hidden />
        <Input
          id={id} role="combobox" aria-expanded={open} aria-controls={list} aria-autocomplete="list" autoComplete="off"
          aria-activedescendant={open && choices[at] ? `${list}-${at}` : undefined} className="ps-9 pointer-coarse:h-11"
          lang={open || !picked ? undefined : lang(picked.name)} value={open ? typed : picked?.name ?? ""}
          placeholder={open || !nobody ? t("اكتب الاسم أو الرقم") : nobody}
          onChange={(e) => type(e.target.value)} onClick={() => setOpen(true)} onBlur={close}
          onKeyDown={(e) => {
            const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
            if (step) { e.preventDefault(); if (!open) setOpen(true); else if (choices.length) setAt((at + step + choices.length) % choices.length); }
            else if (e.key === "Escape" && open) { e.preventDefault(); e.stopPropagation(); close(); }
            else if (e.key === "Enter" && open) {
              // The form isn't sent from here. What was typed picks somebody only when it is theirs alone.
              e.preventDefault();
              const one = choices[at] ?? (typed.trim() && parties.length === 1 ? choices.find((c) => c.key === parties[0].id) : undefined);
              if (one) choose(one);
            }
          }}
        />
      </div>
      {open && (
        <div className="mt-1 rounded-lg border border-line bg-card p-1 shadow-sm">
          <ul id={list} role="listbox" className="grid gap-0.5">
            {choices.map((choice, i) => (
              <li
                key={choice.key} id={`${list}-${i}`} role="option" aria-selected={choice.key === picked?.id}
                className={cn("flex cursor-pointer flex-wrap items-center justify-between gap-x-3 rounded-md px-2 py-1.5 text-sm hover:bg-elevated pointer-coarse:min-h-11",
                  i === at && "bg-elevated", choice.aside && "text-primary")}
                onMouseDown={(e) => e.preventDefault() /* the field keeps the focus: losing it closes the list */} onClick={() => choose(choice)}
              >
                <span className="min-w-0 font-semibold" lang={lang(choice.words)}>{choice.words}</span>
                {choice.phone && <span className="num text-xs text-muted" dir="ltr">{choice.phone}</span>}
              </li>
            ))}
          </ul>
          {found.isError ? <p className="m-0 p-2 text-xs text-destructive">{(found.error as Error).message}</p>
            : waiting ? <div className="grid place-items-center p-2"><Spinner /></div>
              : !parties.length ? <p className="m-0 p-2 text-xs text-muted">{t("محدش بالاسم أو الرقم ده.")}</p>
                : (found.data?.length ?? 0) > SHOWN && <p className="m-0 p-2 text-xs text-muted">{t("فيه غيرهم. اكتب الاسم أو الرقم.")}</p>}
        </div>
      )}
    </div>
  );
}
