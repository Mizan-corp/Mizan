import { Badge } from "@/components/kit/badge";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "./sampleStrings";

/** «تجريبي», beside a sample record's name or on a figure that counts sample data. Quiet on purpose: in a
 * new shop every row has one, and the row's own status is what should stand out. A record that doesn't say
 * it is a sample is a real one. */
export function SampleTag({ show, className }: { show: boolean | undefined; className?: string }) {
  const { t } = useErpText();
  if (!show) return null;
  return <Badge variant="outline" className={cn("h-4 px-1.5 font-sans text-[10px] font-normal normal-case tracking-normal text-muted-foreground", className)}>{t("تجريبي")}</Badge>;
}
