import { useEffect, useRef } from "react";
import { ScanBarcode, X } from "lucide-react";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import type { Product } from "../hooks/useTill";
import "../posStrings";

/** A scanned code that added nothing. `unknown`: no product has it. `cut`: none does, and it came with a long pause
 * in it, so it may be a part of one. `error`: it couldn't be looked up. `two`: «1,500*code» of something weighed, where 1,500 may be 1.5;
 * `product`: picked by its name, which is then the `code`. `unsold`: all there is of it has expired or is on hold, or it was waiting for its price; `code` is its name, and `error` says so. */
export interface MissedCode { code: string; why: "unknown" | "cut" | "error" | "two" | "unsold"; error?: string; of?: { typed: string; name: string; unit: string }; product?: Product }

/** They stay until the cashier has read them: he looks at the goods while scanning, not at the screen. */
export function MissedCodes({ codes, onSeen, onPick }: {
  codes: MissedCode[]; onSeen: (code: string) => void; onPick: (code: string, qty: string) => void;
}) {
  const { t, tf, en } = useErpText();
  // On a phone the product tapped may be far below this list, which alone says why it wasn't added.
  const newest = useRef<HTMLLIElement>(null), last = codes.at(-1);
  useEffect(() => { if (last) newest.current?.scrollIntoView?.({ block: "nearest" }); }, [last]);
  if (!codes.length) return null;
  return (
    <ul role="alert" className="mt-2 max-h-40 space-y-1 overflow-y-auto">
      {codes.map(({ code, why, error, of }) => (
        <li key={code} ref={code === last?.code ? newest : undefined} className="scroll-mt-20 flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive/10 ps-3 text-sm text-destructive-ink">
          <ScanBarcode className="size-4 shrink-0" aria-hidden />
          {of ? (
            <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 py-2">
              <p className="min-w-0">{tf("«{name}» لسه ما اتضافش. كتبت {typed}.", { name: of.name, typed: of.typed })}</p>
              <TwoReadings typed={of.typed} unit={unitName(of.unit, en)} onPick={(qty) => onPick(code, qty)} />
            </div>
          ) : why === "unsold" ? <p className="min-w-0 flex-1 py-2">{error}</p> : (
            <p className="min-w-0 flex-1 py-2">
              <bdi dir="ltr" className="num font-bold break-all">{code}</bdi>{" "}
              {why === "error" ? tf("ما اتضافش، لأننا ما عرفناش ندوّر عليه: {why}", { why: error ?? "" })
                : t(why === "cut" ? "الباركود ما اتقراش كله. امسحه تاني." : "ما اتضافش: مفيش منتج عليه الباركود ده.")}
            </p>
          )}
          <button type="button" onClick={() => onSeen(code)} aria-label={tf("شيل {code} من هنا", { code })}
            className="grid size-9 shrink-0 place-items-center rounded-md hover:bg-destructive/10 pointer-coarse:size-11">
            <X className="size-4" aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}
