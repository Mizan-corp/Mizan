// Where moving goods between branches went, on the pages that did it before.
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowLeftRight, ArrowRight } from "lucide-react";
import { useTenantNav } from "@app/lib/tenant";
import { HOME } from "./api";
import { useWords } from "./words";

export function ToTransfers() {
  const { t, en } = useWords();
  const { tenantTo } = useTenantNav();
  const Go = en ? ArrowRight : ArrowLeft;
  return (
    <p className="flex flex-wrap items-center gap-x-3 gap-y-1 self-start rounded-xl border border-line bg-card px-4 py-2 text-[14px]">
      <ArrowLeftRight className="size-5 shrink-0 text-muted-foreground" aria-hidden />{t("نقل البضاعة بين الفروع وطلبها بقوا في صفحة لوحدهم.")}
      <Link to={tenantTo(HOME)} className="inline-flex min-h-11 items-center gap-1.5 font-medium text-primary underline-offset-4 hover:underline md:min-h-9">{t("افتح التحويلات")}<Go className="size-4" aria-hidden /></Link>
    </p>
  );
}
