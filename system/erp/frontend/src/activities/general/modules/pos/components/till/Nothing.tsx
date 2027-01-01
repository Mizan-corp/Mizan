import { ErrorBox, Spinner } from "@/components/ui";
import { Kbd } from "@/components/kit/kbd";
import { printReceipt } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import type { Till } from "../../hooks/useTill";
import { NoProducts } from "../NoProducts";
import { Held } from "./TillDialogs";
import "../../tillStrings";

/** Before the first item: the held sales, and the last one's receipt. */
export function Nothing({ till }: { till: Till }) {
  const { t } = useErpText();
  const { held, lastSale, products, search } = till;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto px-6 py-7 text-muted-foreground">
      {till.branchError ? <ErrorBox message={till.branchError.message} onRetry={() => till.reloadBranches()} />
        : !search && products.data?.items.length === 0 ? <NoProducts searched={false} /> : (<>
          {held.length > 0 && <section><h3 className="mb-1.5 font-bold text-foreground">{t("متعلّقة")}</h3><Held till={till} /></section>}
          {till.opening ? <p role="status" className="flex items-center gap-2.5"><Spinner />{t("بنفتح أصناف الفرع. اللي تمسحه دلوقتي هينزل أول ما تفتح.")}</p> : <p>{t("أول صنف تمسحه هينزل هنا.")}</p>}
          {lastSale && !till.saleDone && (
            <p className="flex flex-wrap items-center gap-x-2">{t("آخر فاتورة")} <span className="num text-foreground">{lastSale.invoice_number}</span>
              <button type="button" className="min-h-11 font-semibold text-primary hover:underline" onClick={() => void printReceipt(lastSale.id)}>{t("اطبع الإيصال")}</button><Kbd>F7</Kbd></p>
          )}
        </>)}
    </div>
  );
}
