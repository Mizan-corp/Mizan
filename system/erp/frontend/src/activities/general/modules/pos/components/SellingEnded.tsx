import { Lock } from "lucide-react";
import { Card } from "@/components/ui";
import { HowToPay } from "@app/components/PlanEndBanner";
import type { Access } from "@app/lib/access";
import { useErpText } from "@app/lib/erpStrings";
import { useSaleQueue } from "@app/lib/saleSync";
import "@app/components/planEndStrings";

const WHY = {
  trial: "انتهت الفترة التجريبية، فلا يمكن بدء بيع جديد.",
  paid: "انتهى الاشتراك، فلا يمكن بدء بيع جديد.",
  licence: "ترخيص ميزان على هذا الجهاز غير ساري، فلا يمكن بدء بيع جديد.",
};

/** In place of the products and the cart: said before a sale is started, not when the customer pays. */
export function SellingEnded({ why, pays }: { why: NonNullable<Access["ended"]>; pays: boolean }) {
  const { t, tf } = useErpText();
  const saved = useSaleQueue().mine.length;
  return (
    <Card className="mx-auto flex w-full max-w-xl flex-col items-center gap-3 p-6 text-center sm:p-8">
      <span className="grid size-12 place-items-center rounded-full bg-destructive/10 text-destructive-ink"><Lock className="size-6" aria-hidden /></span>
      <div role="alert" className="flex flex-col gap-2">
        <h2 className="text-lg font-bold">{t("البيع متوقف")}</h2>
        <p className="text-sm leading-7">{t(WHY[why])}</p>
        <p className="text-sm leading-7">{t(pays ? "ادفع ليعود البيع. يفتح وحده هنا بعد تأكيد الدفع." : "كلّم صاحب المحل. يعود البيع هنا وحده بعد التجديد.")}</p>
      </div>
      {pays && <HowToPay className="min-h-11" />}
      {saved > 0 && (
        <p className="text-xs leading-6 text-muted-foreground">
          {tf("على هذا الجهاز فواتير محفوظة لم تُرسل ({n}). لا تُحذف، وما بيع منها قبل الانتهاء يُرسل وحده.", { n: saved })}
        </p>
      )}
    </Card>
  );
}
