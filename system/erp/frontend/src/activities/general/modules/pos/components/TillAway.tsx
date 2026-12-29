import { useQuery } from "@tanstack/react-query";
import { dateTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { syncedHere } from "../offlineTill";
import type { Shift } from "./ShiftDialogs";
import "../shiftStrings";

/** Closing a shift on any device but its till: when that till was last heard from (`since`), for it may hold sales
 * nobody else can see; null on the till itself. Another till of the branch isn't it, however busy. What this device
 * holds, `UnsentNotice` counts. */
export function useTillAway(since: string | null | undefined, shift: Pick<Shift, "warehouse_id" | "cashier_id"> | null): string | null {
  const own = useQuery({
    queryKey: ["till-synced", shift?.warehouse_id, shift?.cashier_id, since],
    queryFn: () => syncedHere(shift!.warehouse_id!, shift!.cashier_id!),
    enabled: !!since && !!shift?.warehouse_id && !!shift.cashier_id,
    networkMode: "always",
    retry: false,
  });
  if (!since || own.isPending || (own.data && Date.parse(own.data) >= Date.parse(since))) return null;
  return since;
}

export function TillAway({ since, stopped }: { since: string | null; stopped?: boolean }) {
  const { tf } = useErpText();
  if (!since) return null;
  return (
    <p role="alert" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs leading-5 text-warning-ink">
      {tf(stopped
        ? "آخر اتصال لنقطة بيع هذه الوردية: {when}، وقد تكون عليها فواتير لم تُرسل بعد. ادخل بحسابك على الجهاز نفسه وأرسلها أولًا إن أمكن، وإلا ظهرت نقديتها زيادة إلى أن تصل."
        : "آخر اتصال لنقطة بيع هذه الوردية: {when}، وقد تكون عليها فواتير لم تُرسل بعد. صِلها بالإنترنت أولًا إن أمكن، وإلا ظهرت نقديتها زيادة إلى أن تصل.", { when: dateTime(since) })}
    </p>
  );
}
