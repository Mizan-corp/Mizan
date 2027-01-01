import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

/** One field of the guide, or a part of it, with a line above it. */
export function Field({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("border-t border-border px-4 pt-4 pb-4.5 first:border-t-0 sm:px-5", className)}>{children}</div>;
}

export function Panel({ children }: { children: ReactNode }) {
  return <section className="rounded-xl border border-border bg-card">{children}</section>;
}

/** What is wrong with a field, under it. */
export function Wrong({ id, children }: { id: string; children: ReactNode }) {
  return <p id={id} role="alert" className="mt-1.5 text-[13px] text-destructive-ink">{children}</p>;
}
