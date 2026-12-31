// The discount on an order's bill, in one row: the till's own control and rules, with who gave it. The same row is on the
// bill and in the payment. DISCOUNT.md in the design repository.
import type { ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { D, formatTime, money, signedMoney } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { useDiscountLimit } from "@activities/general/modules/pos/api";
import { DiscountControl, WHOLE_SALE } from "@activities/general/modules/pos/components/DiscountControl";
import type { Discount } from "@activities/general/modules/pos/lib";
import { type Given, liveKeys, type Order, ordersApi } from "../ordersApi";

/** What the row says. `by` is missing on a takeaway that isn't sent yet: whoever orders it gives it. */
export interface Less { before: string; discount: Given | null; old?: Order["bill_old"] }

/** Why a bill can't be paid with the discount it has, and whom to call. */
export function useOver() {
  const { t, tf } = useErpText();
  const gives = D(useDiscountLimit()).gt(0);
  return (d: Given | null) => (d?.over ? `${tf("أصناف اتلغت بعد الخصم، وبقى أكبر من المسموح: {most}.", { most: money(d.most) })} ${gives ? t("غيّره قبل الدفع.") : t("محتاج مدير يغيّره.")}` : null);
}

/** `paying`: the payment step says itself why it waits. `print`: a button for the bill, where the screen has none. */
export function BillDiscount({ before, discount, old, paying, print, onGive }: Less & { paying?: boolean; print?: ReactNode; onGive: (d: Discount | null) => Promise<void> }) {
  const { t } = useErpText();
  const over = useOver()(discount);
  const { toast } = useToast();
  const max = useDiscountLimit();
  const gives = D(max).gt(0);
  if (!discount && !gives && !old) return null;
  const same = (d: Discount | null) => d?.kind === discount?.kind && D(d?.value ?? 0).eq(discount?.value ?? 0);
  const set = (d: Discount | null) => { if (!same(d)) onGive(d).catch((e: Error) => toast("error", e.message)); };
  const row = discount && (
    <>
      <span className="min-w-0 text-start">{t("خصم")}{discount.kind === "percent" && <>{" "}<span className="num">{D(discount.value).toString()}%</span></>}
        {discount.by && <small className="block truncate font-normal text-muted-foreground"><bdi>{discount.by}</bdi>{discount.at && <> · {formatTime(discount.at)}</>}</small>}</span>
      <span className="num text-success-ink">{signedMoney("−", discount.off)}</span>
    </>
  );
  const line = "flex min-h-11 w-full items-center justify-between gap-3 font-semibold";
  return (
    <div className={paying ? undefined : "border-t border-border pt-1.5"}>
      {discount && <p className="flex min-h-8 items-center justify-between text-muted-foreground"><span>{t("قبل الخصم")}</span><span className="num">{money(before)}</span></p>}
      {gives ? (
        <div className="group/off flex min-h-11 flex-wrap items-center justify-between gap-2">
          <span className="hidden font-semibold group-has-data-[discount-open]/off:inline max-lg:basis-full">{t("خصم على الحساب")}</span>
          <DiscountControl what={WHOLE_SALE} name={t("الحساب كله")} of={D(before)} value={discount && { kind: discount.kind, value: D(discount.value).toString() }} max={max} onSet={set} onDone={() => undefined} ok
            className={`${line} text-primary hover:underline`} face={() => row || <span>{t("ضيف خصم على الحساب")}</span>} />
        </div>
      ) : row && <div className={line}>{row}</div>}
      {over && !paying && <p role="alert" className="mt-1 rounded-xl bg-warning/15 px-3.5 py-2.5 font-semibold text-warning-ink">{over}</p>}
      {old && !over && <div className="mt-1 flex items-center justify-between gap-3 rounded-xl bg-warning/15 px-3.5 py-2.5 font-semibold text-warning-ink">
        <p role="status">{old === "without" ? t("الحساب اتطبع قبل الخصم. اطبعه تاني.") : t("الحساب اتطبع بالخصم القديم. اطبعه تاني.")}</p>{print}</div>}
    </div>
  );
}

/** Gives an order its discount, on the server. */
export function useGive(branch: string, order: Pick<Order, "id"> | null) {
  const qc = useQueryClient();
  return async (d: Discount | null) => {
    await ordersApi.give(order!.id, d);
    await qc.invalidateQueries({ queryKey: liveKeys.orders(branch) });
  };
}
