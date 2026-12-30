import { Lock } from "lucide-react";

import { ErrorBox, Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import type { Till } from "../../hooks/useTill";
import { AmountBox } from "../AmountBox";
import { WithKeypad } from "../Keypad";
import { OpeningCashSource } from "../OpeningCashSource";
import "../../tillStrings";

/** Opening the shift happens where paying does: nothing can be charged without it. */
export function OpenShift({ till, onBack }: { till: Till; onBack?: () => void }) {
  const { t } = useErpText();
  const { openShift, initialAmount, setInitialAmount, leftInDrawer, warehouses, warehouseId, canOpenShift } = till;
  const here = warehouses.find((w) => w.id === warehouseId);
  return (
    <form className="flex flex-1 flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (here && !openShift.isPending) openShift.mutate(here); }}>
      <Lock className="size-6.5 text-primary" aria-hidden />
      <h3 className="text-lg font-bold">{t("الوردية مقفولة")}</h3>
      {!canOpenShift ? <p className="text-muted-foreground">{t("فتح الوردية محتاج صلاحية «الورديات والدرج». اطلبها من المدير.")}</p> : (<>
        <p className="text-muted-foreground">{t("عدّ الفكة اللي في الدرج وابدأ. الفاتورة اللي قدامك مستنياك.")}</p>
        <WithKeypad><label className="flex items-center justify-between gap-3"><span className="font-semibold">{t("في الدرج")}</span>
          <AmountBox id="pos-opening" submits placeholder="0" value={initialAmount === "0" ? "" : initialAmount} onType={setInitialAmount}
            className="num h-14 w-44 rounded-xl text-end text-2xl font-bold" /></label></WithKeypad>
        <OpeningCashSource left={leftInDrawer} />
        {openShift.isError && <ErrorBox message={(openShift.error as Error).message} />}
        <button type="submit" disabled={openShift.isPending || !here} className="mt-auto grid min-h-18 place-items-center rounded-xl bg-primary text-lg font-bold text-primary-foreground hover:bg-primary-hover disabled:opacity-60">
          {openShift.isPending ? <Spinner /> : t("افتح الوردية")}</button>
      </>)}
      {onBack && <button type="button" onClick={onBack} className="min-h-11 font-semibold text-primary hover:underline">{t("كمّل من غير كاش")}</button>}
    </form>
  );
}
