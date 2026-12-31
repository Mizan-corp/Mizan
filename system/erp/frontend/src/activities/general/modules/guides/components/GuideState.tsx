import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "../guidesStrings";

export default function GuideState({ published }: { published: boolean }) {
  const { t } = useErpText();
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[13px] whitespace-nowrap", published ? "font-medium text-success-ink" : "text-muted-foreground")}>
      <span className={cn("size-2 rounded-full border", published ? "border-success bg-success" : "border-muted-foreground")} aria-hidden />
      {published ? t("على الموقع") : t("مسودة")}
    </span>
  );
}
