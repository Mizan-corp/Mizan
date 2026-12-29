import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { PaySourceSelect, sourceFields, useOnlySource } from "@app/components/PaySourceSelect";
import { TenantLink } from "@app/lib/tenant";
import { useSay } from "../day/words";

/** Where money taken now goes. Cash goes into the user's own open drawer in the visit's branch; with none open there, he picks the safe or
 *  the wallet it went into. Asked again each time, because a shift may have opened or closed since. */
export function useMoneyTo(warehouse_id: string | null | undefined) {
  const [picked, setPicked] = useState("");
  const only = useOnlySource();
  const { data: drawer, isError } = useQuery({
    queryKey: ["clinic-drawer", warehouse_id ?? ""],
    queryFn: () => api.get<{ branch: string; open: boolean }>("/clinic/drawer", { warehouse_id: warehouse_id || undefined }),
    staleTime: 0, retry: false,
  });
  const asks = isError || drawer?.open === false;
  const source = asks ? picked || only : "";
  return { drawer, asks, source, setPicked, ready: !!drawer?.open || !!source, fields: source ? sourceFields(source) : {} };
}

/** Says which drawer before the money is taken, or asks for the safe or the wallet. */
export default function MoneyTo({ id, to }: { id: string; to: ReturnType<typeof useMoneyTo> }) {
  const { L } = useSay();
  const canOpen = useAuth((s) => s.can)("shifts|shifts:own");
  const branch = to.drawer?.branch ? <bdi className="inline-block">{to.drawer.branch}</bdi> : L("الفرع ده", "this branch");
  if (!to.asks) {
    return <p aria-live="polite" className="text-sm text-muted">{to.drawer && <>{L("الكاش هيدخل درج ورديتك المفتوحة في ", "The cash goes into your open shift's drawer at ")}{branch}.</>}</p>;
  }
  return (
    <div>
      <label htmlFor={id} className="font-semibold">{L("استلمت الفلوس في", "Where did the money go?")}</label>
      <p id={`${id}-why`} aria-live="polite" className="text-sm text-muted">
        {to.drawer && <>{L("مفيش وردية مفتوحة ليك في ", "You have no shift open at ")}{branch}. </>}
        {L("اختار الخزنة أو المحفظة اللي استلمت المبلغ", "Pick the safe or the wallet that took the money")}
        {canOpen ? <>{L("، أو ", ", or ")}<TenantLink to="/shifts" className="font-semibold underline underline-offset-4">{L("افتح وردية", "open a shift")}</TenantLink>.</> : "."}
      </p>
      <PaySourceSelect id={id} className="mt-2 h-11 w-full" value={to.source} onChange={to.setPicked} aria-describedby={`${id}-why`} />
    </div>
  );
}
