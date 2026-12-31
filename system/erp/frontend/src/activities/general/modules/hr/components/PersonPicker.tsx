// The employee whose day is recorded, found by name or code, each with the code, job and shift that tell two of the same name apart.
import { useId, useState } from "react";
import { Input } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useText } from "../strings";

/** Somebody whose attendance the reader records: never their pay. `own`: the reader, whose days somebody else writes. */
export interface Person {
  id: string; name: string; emp_code: string | null; position: string | null; own: boolean;
  shift_name: string | null; shift_start: string | null; shift_end: string | null; shift_schedule: string | null;
}
const SHOWN = 8;

export function PersonPicker({ id, people, value, autoFocus, onPick }: { id: string; people: Person[]; value: string; autoFocus?: boolean; onPick: (id: string) => void }) {
  const { L } = useText();
  const list = useId();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [at, setAt] = useState(-1);
  const look = typed.trim().toLowerCase();
  const found = people.filter((p) => !look || p.name.toLowerCase().includes(look) || p.emp_code?.toLowerCase().includes(look));
  const shown = found.slice(0, SHOWN), picked = people.find((p) => p.id === value);
  const close = () => { setOpen(false); setTyped(""); setAt(-1); };
  const choose = (p: Person) => { onPick(p.id); close(); };
  return (
    <div>
      <Input id={id} autoFocus={autoFocus} role="combobox" aria-expanded={open} aria-controls={list} aria-autocomplete="list" autoComplete="off"
        aria-activedescendant={open && shown[at] ? `${list}-${at}` : undefined} dir="auto" className="max-md:h-11 rtl:placeholder:text-right ltr:placeholder:text-left"
        value={open ? typed : picked?.name ?? ""} placeholder={open ? L("اكتب الاسم أو الكود", "Type a name or a code") : L("اختار الموظف", "Choose the employee")}
        onChange={(e) => { setTyped(e.target.value); setOpen(true); setAt(-1); }} onClick={() => setOpen(true)} onBlur={close}
        onKeyDown={(e) => {
          const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
          if (step) { e.preventDefault(); if (!open) setOpen(true); else if (shown.length) setAt((Math.max(at, step < 0 ? 0 : -1) + step + shown.length) % shown.length); }
          else if (e.key === "Escape" && open) { e.preventDefault(); e.stopPropagation(); close(); }
          else if (e.key === "Enter" && open) {
            e.preventDefault(); // the form isn't sent from here
            const one = shown[at] ?? (look && found.length === 1 ? found[0] : undefined);
            if (one) choose(one);
          }
        }} />
      {open && (
        <div className="mt-1 rounded-lg border border-line bg-card p-1 shadow-sm">
          <ul id={list} role="listbox" aria-label={L("الموظف", "Employee")} className="grid max-h-72 gap-0.5 overflow-y-auto">
            {shown.map((p, i) => (
              <li key={p.id} id={`${list}-${i}`} role="option" aria-selected={p.id === value}
                className={cn("cursor-pointer rounded-md px-2.5 py-2 text-sm hover:bg-elevated max-md:min-h-11", i === at && "bg-elevated")}
                onMouseDown={(e) => e.preventDefault() /* the field keeps the focus: losing it closes the list */} onClick={() => choose(p)}>
                <span className="block font-medium"><bdi>{p.name}</bdi></span>
                <span className="block text-[13px] text-muted"><Who person={p} /></span>
              </li>
            ))}
          </ul>
          {!shown.length ? <p className="p-2 text-xs text-muted">{L("محدش بالاسم أو الكود ده.", "Nobody has that name or code.")}</p>
            : found.length > SHOWN && <p className="p-2 text-xs text-muted">{L("فيه غيرهم. اكتب الاسم أو الكود.", "There are more. Type a name or a code.")}</p>}
        </div>
      )}
    </div>
  );
}

/** «104 · فني صيانة · الصباحية (09:00–17:00)» */
function Who({ person: p }: { person: Person }) {
  const { L } = useText();
  const parts = [
    p.emp_code && <span className="num" dir="ltr">{p.emp_code}</span>,
    p.position && <bdi>{p.position}</bdi>,
    p.shift_name ? <><bdi>{p.shift_name}</bdi> (<span className="num" dir="ltr">{p.shift_start}–{p.shift_end}</span>)</>
      : p.shift_schedule ? <span className="num" dir="ltr">{p.shift_schedule}</span> : L("من غير وردية", "No shift"),
  ].filter(Boolean);
  return parts.map((part, i) => <span key={i} className="inline-block whitespace-pre">{i > 0 && " · "}{part}</span>);
}
