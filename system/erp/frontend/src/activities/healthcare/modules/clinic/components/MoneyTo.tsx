import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { PaySourceSelect, sourceFields, useOnlySource } from "@app/components/PaySourceSelect";
import { TenantLink } from "@app/lib/tenant";
import { useSay } from "../day/words";

/** Where money taken now goes. Cash goes into the user's own open drawer in the visit's branch; with none open there, or when it was paid
 *  another way, he picks the safe, the bank account or the wallet it went into. Asked again each time, because a shift may have opened or closed since. */
export function useMoneyTo(warehouse_id: string | null | undefined) {
  const [picked, setPicked] = useState("");
  const [other, setOther] = useState(false);
  const only = useOnlySource(warehouse_id, undefined, true);
  const { data: drawer, isError } = useQuery({
    queryKey: ["clinic-drawer", warehouse_id ?? ""],
    queryFn: () => api.get<{ branch: string; open: boolean }>("/clinic/drawer", { warehouse_id: warehouse_id || undefined }),
    staleTime: 0, retry: false,
  });
  const closed = isError || drawer?.open === false;
  const asks = closed || other;
  const source = asks ? picked || only : "";
  return { warehouse_id, drawer, closed, asks, source, setPicked, setOther, ready: asks ? !!source : !!drawer?.open, fields: source ? sourceFields(source) : {} };
}

/** A card or a transfer, while cash would go into the drawer. */
export function OtherWay({ to, ...rest }: { to: ReturnType<typeof useMoneyTo>; disabled?: boolean; className?: string }) {
  const { L } = useSay();
  if (to.asks || !to.drawer) return null;
  return <Button type="button" variant="ghost" {...rest} onClick={() => to.setOther(true)}>{L("دفع بطريقة تانية", "Paid another way")}</Button>;
}

/** Says which drawer before the money is taken, or asks for the safe or the wallet. */
export default function MoneyTo({ id, to }: { id: string; to: ReturnType<typeof useMoneyTo> }) {
  const { L } = useSay();
  const canOpen = useAuth((s) => s.can)("shifts|shifts:own");
  const chosen = to.asks && !to.closed;
  useEffect(() => {
    const list = chosen && document.getElementById(id);
    if (!list) return;
    list.focus();
    list.closest("form")?.querySelector("button[type=submit]")?.scrollIntoView?.({ block: "nearest" }); // the list pushes it off a short screen
  }, [chosen, id]);
  const branch = to.drawer?.branch ? <bdi className="inline-block">{to.drawer.branch}</bdi> : L("الفرع ده", "this branch");
  if (!to.asks) {
    return <p aria-live="polite" className="text-sm text-muted">{to.drawer && <>{L("الكاش هيدخل درج ورديتك المفتوحة في ", "The cash goes into your open shift's drawer at ")}{branch}.</>}</p>;
  }
  return (
    <div>
      <label htmlFor={id} className="font-semibold">{L("استلمت الفلوس في", "Where did the money go?")}</label>
      <p id={`${id}-why`} aria-live="polite" className="text-sm text-muted">
        {to.closed && to.drawer && <>{L("مفيش وردية مفتوحة ليك في ", "You have no shift open at ")}{branch}. </>}
        {to.closed ? L("اختار الخزنة أو المحفظة اللي استلمت المبلغ", "Pick the safe or the wallet that took the money")
          : L("اختار الحساب البنكي أو المحفظة أو الخزنة اللي استلمت المبلغ", "Pick the bank account, the wallet or the safe that took the money")}
        {to.closed && canOpen ? <>{L("، أو ", ", or ")}<TenantLink to="/shifts" className="font-semibold underline underline-offset-4">{L("افتح وردية", "open a shift")}</TenantLink>.</> : "."}
      </p>
      <PaySourceSelect into id={id} branch={to.warehouse_id} emptyLabel={L("— اختار الخزنة أو البنك أو المحفظة —", "— Choose the safe, bank or wallet —")}
        className="mt-2 h-11 w-full" value={to.source} onChange={to.setPicked} aria-describedby={`${id}-why`} />
      {!to.closed && <Button type="button" variant="ghost" className="-mx-3 mt-1 h-11 text-primary" onClick={() => to.setOther(false)}>{L("كاش في الدرج", "Cash in the drawer")}</Button>}
    </div>
  );
}
