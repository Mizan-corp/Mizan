/**
 * The frames dashboard widgets render in (ADR-006 phase 5). A module's widget (declared in its
 * manifest's "widgets", registered in its index.ts) draws its content inside one of these; the
 * dashboard places it on the grid by the size the manifest gives it.
 */
import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { SampleTag } from "@app/components/SampleTag";

type Tone = "default" | "warn";

/** A small figure: label, icon, the value, and a footer line. */
export function KpiCard({ label, icon: Icon, tone = "default", sample, children, footer }: {
  label: string;
  /** The figure counts sample data. */
  sample?: boolean;
  icon: LucideIcon;
  tone?: Tone;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const warn = tone === "warn";
  return (
    <div className={cn("precision-surface flex h-full flex-col justify-between gap-3 rounded-xl p-4", warn && "border-amber-500/40 bg-amber-500/[0.03]")}>
      <div className="flex items-center justify-between text-muted-foreground">
        <span className="flex flex-wrap items-center gap-1.5 text-xs font-medium text-muted-foreground">{label}<SampleTag show={!!sample} /></span>
        <div className={cn("flex size-7 items-center justify-center rounded-lg", warn ? "bg-amber-500/15 text-amber-600 dark:text-amber-400" : "bg-primary/10 text-primary")}>
          <Icon className="size-3.5" />
        </div>
      </div>
      <div>
        {children}
        {footer && <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-border/50 pt-2 text-[11px] text-muted-foreground">{footer}</div>}
      </div>
    </div>
  );
}

/** A list or chart with a title bar and an optional action. */
export function PanelCard({ label, icon: Icon, iconClassName, sample, action, stacked, children, className }: {
  label: ReactNode;
  icon: LucideIcon;
  iconClassName?: string;
  /** Its figures count sample data. */
  sample?: boolean;
  action?: ReactNode;
  /** On a phone the action goes on a line under the title, which is then whole. */
  stacked?: boolean;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={cn("precision-surface flex h-full flex-col overflow-hidden rounded-2xl", className)}>
      <div className={cn("flex items-center justify-between gap-2 border-b border-border/80 bg-card p-3.5", stacked && "max-sm:flex-col max-sm:items-start")}>
        <div className="flex min-w-0 items-center gap-2">
          <Icon className={cn("size-4 shrink-0 text-primary", iconClassName)} />
          <h2 className="truncate text-xs font-bold text-foreground">{label}</h2>
          <SampleTag show={!!sample} />
        </div>
        {action}
      </div>
      <div className="flex-1 p-2">{children}</div>
    </section>
  );
}
