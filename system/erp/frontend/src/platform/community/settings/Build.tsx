import { ExternalLink } from "lucide-react";
import { cn } from "@/lib/utils";
import { HELP, PANEL, ROW } from "@app/framework/settings/SettingRow";
import { useErpText } from "@app/lib/erpStrings";
import "../communityStrings";

/** Where whoever writes an add-on finds how. */
export default function Build() {
  const { t } = useErpText();
  return (
    <div className={cn(PANEL, "max-w-[47.5rem]")}>
      <a href="https://dev.allmizan.live" target="_blank" rel="noreferrer" className={cn(ROW, "flex items-center justify-between gap-6 transition-colors hover:bg-secondary/40 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring")}>
        <span><span className="block font-medium">{t("عايز تعمل إضافة بنفسك؟")}</span><span className={cn(HELP, "block")}>{t("الشرح والمفاتيح في موقع المطورين.")}</span></span>
        <ExternalLink className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      </a>
    </div>
  );
}
