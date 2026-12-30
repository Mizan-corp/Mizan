// What the books miss while Accounting is off: said in the window that turns it off, and by one of its own once it is on again.
import { Link } from "react-router-dom";
import { BookOpen } from "lucide-react";
import { dayMonth } from "@/lib/format";
import { Button, Modal } from "@/components/ui";
import { useTenantNav } from "@app/lib/tenant";
import { useMissingDays, useMissingWords } from "../missingDays";
import { useAccountingState } from "./shared";

export function TurningOff() {
  const { t } = useMissingWords();
  if (!useAccountingState().data?.opening_entry) return null; // no books yet: there is nothing for them to miss
  return (
    <p className="flex gap-2">
      <BookOpen size={18} className="mt-0.5 shrink-0 text-muted" aria-hidden />
      <span>{t("اللي هيحصل وهي مقفولة مش هينزل في الدفاتر. لما تشغّلها تاني هنعرض عليك تسجّله بتاريخه.")}</span>
    </p>
  );
}

export function TurnedOn({ onClose }: { onClose: () => void }) {
  const { t, tf, days: many } = useMissingWords();
  const { tenantTo } = useTenantNav();
  const missing = useMissingDays("always");
  const days = missing.isFetchedAfterMount ? missing.data?.days.filter((d) => !d.said_at) ?? [] : [];
  const first = days[0]?.day, last = days[days.length - 1]?.day;
  return (
    <Modal open={days.length > 0} onClose={onClose} title={t("اشتغلت «المحاسبة»")}>
      <div className="flex flex-col gap-4 text-sm">
        <p className="leading-relaxed">{tf(first === last ? "فيه {days} ({from}) مش في الدفاتر، لأن المحاسبة كانت مقفولة. اللي حصل فيه متسجل عندك." : "فيه {days} بين {from} و{to} مش في الدفاتر، لأن المحاسبة كانت مقفولة. اللي حصل فيهم متسجل عندك.",
          { days: many(days.length), from: dayMonth(first), to: dayMonth(last) })}</p>
        <div className="flex flex-wrap gap-2">
          <Button asChild><Link to={tenantTo("/accounting/missing-days")} className="inline-flex h-9 items-center rounded-md px-4 text-sm font-medium pointer-coarse:h-11">{t("شوف الأيام وسجّلها")}</Link></Button>
          <Button variant="outline" onClick={onClose}>{t("بعدين")}</Button>
        </div>
      </div>
    </Modal>
  );
}
