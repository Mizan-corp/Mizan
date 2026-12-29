import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { askWhetherMoved, holdsSomething, leaveFor, newHost, useMoved } from "@app/lib/movedAddress";
import "./shellStrings";

/** At an address the shop had before, while this device still holds sales here (lib/movedAddress). */
export function MovedBanner() {
  const { t, tf } = useErpText();
  const slug = useMoved((s) => s.slug);
  const reachable = useConnection((s) => s.reachable);
  const [holds, setHolds] = useState(true);

  useEffect(() => { if (reachable) void askWhetherMoved(); }, [reachable]);
  useEffect(() => {
    if (!slug) return;
    const look = () => void holdsSomething().then(setHolds);
    look();
    const timer = setInterval(look, 3000);
    return () => clearInterval(timer);
  }, [slug]);

  if (!slug) return null;
  const [before, after] = tf("تغيّر عنوان محلك إلى {host}.", { host: "\n" }).split("\n");
  return (
    <div role="status" className="no-print flex min-h-9 flex-wrap items-center justify-between gap-x-3 gap-y-2 border-b border-border bg-secondary px-4 py-2 text-start text-sm text-foreground md:px-6 md:py-1">
      <span>
        {before}<bdi dir="ltr" className="font-bold break-all">{newHost(slug)}</bdi>{after}{" "}
        {holds
          ? t("على هذا الجهاز بيع لم يكتمل: أكمله هنا أولًا.")
          : t("سجّل دخولك هناك مرة واحدة.")}
      </span>
      {!holds && (
        <Button size="sm" className="h-7 max-sm:h-11 pointer-coarse:h-11" onClick={() => void leaveFor(slug).then((left) => setHolds(!left))}>
          {t("افتح العنوان الجديد")}
        </Button>
      )}
    </div>
  );
}
