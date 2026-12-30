// Where moving goods between branches went, on the pages that did it before.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowLeftRight, ArrowRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { useTenantNav } from "@app/lib/tenant";
import { HOME } from "./api";
import { useWords } from "./words";

/** The card that says what is done on another page, one line for each (Elsewhere). */
export const ELSEWHERE = "self-start rounded-xl border border-line bg-card px-4 py-2 text-[14px]";
export function Elsewhere({ icon, text, to, go, className }: { icon: ReactNode; text: string; to: string; go: string; className?: string }) {
  const { en } = useWords();
  const { tenantTo } = useTenantNav();
  const Go = en ? ArrowRight : ArrowLeft;
  return (
    <p className={cn("flex items-start gap-3 max-md:pt-1.5 md:items-center", className)}>
      <span className="shrink-0 text-muted-foreground [&_svg]:size-5">{icon}</span>
      <span className="flex min-w-0 flex-wrap items-center gap-x-3">{text}
        <Link to={tenantTo(to)} className="inline-flex min-h-11 items-center gap-1.5 font-medium text-primary underline-offset-4 hover:underline md:min-h-9">{go}<Go className="size-4" aria-hidden /></Link></span>
    </p>
  );
}

export function TransfersLine() {
  const { t } = useWords();
  return <Elsewhere icon={<ArrowLeftRight aria-hidden />} text={t("نقل البضاعة بين الفروع وطلبها بقوا في صفحة لوحدهم.")} to={HOME} go={t("افتح التحويلات")} />;
}

export const ToTransfers = () => <div className={ELSEWHERE}><TransfersLine /></div>;
