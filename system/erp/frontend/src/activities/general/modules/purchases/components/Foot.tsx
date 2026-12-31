import type { ReactNode } from "react";

/** The end of a long form in a window: its total and its button, held at the bottom on a phone while the products pass
 * above them; in their place on a computer. */
export function Foot({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-4 max-sm:sticky max-sm:-bottom-4 max-sm:z-10 max-sm:-mx-5 max-sm:-mb-4 max-sm:gap-2 max-sm:border-t max-sm:border-line max-sm:bg-card max-sm:px-5 max-sm:pb-4 max-sm:pt-3">
      {children}
    </div>
  );
}

/** What it comes to, beside its name. */
export function FootTotal({ label, className = "", children }: { label: string; className?: string; children: ReactNode }) {
  return (
    <div className={`flex items-center justify-between gap-3 ${className}`}>
      <span className="text-sm font-semibold text-muted max-sm:text-[13px]">{label}</span>
      <span className="num whitespace-nowrap text-xl font-black">{children}</span>
    </div>
  );
}
