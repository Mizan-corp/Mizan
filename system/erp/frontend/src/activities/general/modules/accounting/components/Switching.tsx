// Once Accounting is on again: what the books missed while it was off. What turning it off does is said by the server (switching.py).
import { Link } from "react-router-dom";
import { dayMonth } from "@/lib/format";
import { Button, Modal } from "@/components/ui";
import { useTenantNav } from "@app/lib/tenant";
import { useMissingDays, useMissingWords } from "../missingDays";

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
