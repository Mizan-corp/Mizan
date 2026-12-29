import { Check } from "lucide-react";
import { cn } from "@/lib/utils";

/** The tick at the start of a phone's row while products are being chosen; the row says it is pressed. */
export function PickMark({ on }: { on: boolean }) {
  return (
    <span aria-hidden className={cn("flex size-6 shrink-0 items-center justify-center rounded-md border", on ? "border-primary bg-primary text-primary-foreground" : "border-border bg-background")}>
      {on && <Check className="size-4" />}
    </span>
  );
}
