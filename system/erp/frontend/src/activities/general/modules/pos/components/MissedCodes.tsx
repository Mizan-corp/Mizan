import { ScanBarcode, X } from "lucide-react";
import { useErpText } from "@app/lib/erpStrings";
import "../posStrings";

/** A scanned code that added nothing. `unknown`: no product has it. `cut`: none does, and it came with a long pause
 * in it, so it may be a part of one. `error`: it couldn't be looked up. */
export interface MissedCode { code: string; why: "unknown" | "cut" | "error"; error?: string }

/** They stay until the cashier has read them: he looks at the goods while scanning, not at the screen. */
export function MissedCodes({ codes, onSeen }: { codes: MissedCode[]; onSeen: (code: string) => void }) {
  const { t, tf } = useErpText();
  if (!codes.length) return null;
  return (
    <ul role="alert" className="mt-2 max-h-40 space-y-1 overflow-y-auto">
      {codes.map(({ code, why, error }) => (
        <li key={code} className="flex items-center gap-2 rounded-lg border border-destructive/30 bg-destructive/10 ps-3 text-sm text-destructive-ink">
          <ScanBarcode className="size-4 shrink-0" aria-hidden />
          <p className="min-w-0 flex-1 py-2">
            <bdi dir="ltr" className="num font-bold break-all">{code}</bdi>{" "}
            {why === "error" ? tf("ما اتضافش، لأننا ما عرفناش ندوّر عليه: {why}", { why: error ?? "" })
              : t(why === "cut" ? "الباركود ما اتقراش كله. امسحه تاني." : "ما اتضافش: مفيش منتج عليه الباركود ده.")}
          </p>
          <button type="button" onClick={() => onSeen(code)} aria-label={tf("شيل {code} من هنا", { code })}
            className="grid size-9 shrink-0 place-items-center rounded-md hover:bg-destructive/10 pointer-coarse:size-11">
            <X className="size-4" aria-hidden />
          </button>
        </li>
      ))}
    </ul>
  );
}
