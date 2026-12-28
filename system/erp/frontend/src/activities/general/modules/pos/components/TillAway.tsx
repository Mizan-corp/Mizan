import { useQuery } from "@tanstack/react-query";
import { dateTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { keptCatalogue } from "../offlineTill";
import "../shiftStrings";

/** In the dialogs that close a shift, on any device but its till: that till hasn't been heard from since `since`,
 * so it may hold sales nobody else can see. What the till itself holds, `UnsentNotice` counts. */
export function TillAway({ since, warehouseId }: { since: string | null | undefined; warehouseId: string | null | undefined }) {
  const { tf } = useErpText();
  const own = useQuery({
    queryKey: ["till-synced", warehouseId, since],
    queryFn: async () => (await keptCatalogue(warehouseId!))?.at ?? null,
    enabled: !!since && !!warehouseId,
    networkMode: "always",
    retry: false,
  });
  if (!since || own.isPending || (own.data && Date.parse(own.data) >= Date.parse(since))) return null;
  return (
    <p role="alert" className="rounded-lg border border-warning/40 bg-warning/10 p-3 text-xs leading-5 text-warning-ink">
      {tf("آخر اتصال لنقطة بيع هذه الوردية: {when}، وقد تكون عليها فواتير لم تُرسل بعد. صِلها بالإنترنت أولًا إن أمكن، وإلا ظهرت نقديتها زيادة إلى أن تصل.", { when: dateTime(since) })}
    </p>
  );
}
