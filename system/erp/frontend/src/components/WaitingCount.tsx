import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "./shellStrings";

/** How many wait on the shop, beside a menu entry (orders and messages from the site). */
export function WaitingCount({ n, className }: { n: number; className?: string }) {
  const { tf } = useErpText();
  if (!n) return null;
  return (
    <span className={cn("num flex h-5 min-w-5 shrink-0 items-center justify-center rounded-full bg-primary px-1.5 text-[11px] font-bold text-primary-foreground", className)}>
      <span aria-hidden>{n > 99 ? "99+" : n}</span>
      <span className="sr-only">{tf("في انتظارك: {n}", { n })}</span>
    </span>
  );
}
