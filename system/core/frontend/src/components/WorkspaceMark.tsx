import { useState } from "react";
import { cn } from "@/lib/utils";

/**
 * The workspace's own identity: the logo its owner uploaded, or the workspace's initial.
 *
 * A surface inside a workspace never draws the platform's mark. A workspace that has not
 * uploaded a logo yet shows its own name (or its first letter), so a visitor always sees whose
 * workspace they are in. The platform admin and the platform's own sign-in, where there is no
 * workspace at all, keep Mizan's identity; those do not use this component.
 */
export function WorkspaceMark({
  name,
  logoUrl,
  size = "md",
  tone = "light",
  className,
}: {
  name?: string | null;
  logoUrl?: string | null;
  size?: "sm" | "md" | "lg" | "xl";
  /** The surface it sits on: "dark" is the deep sign-in cover, "rail" the side rail of any theme. */
  tone?: "light" | "dark" | "rail";
  className?: string;
}) {
  const [broken, setBroken] = useState(false);
  const label = (name ?? "").trim();
  const initial = label ? [...label][0] : "•";
  const box = {
    sm: "size-7 text-[13px]",
    md: "size-9 text-base",
    lg: "size-10 text-lg",
    xl: "size-16 text-2xl",
  }[size];
  const skin =
    tone === "dark"
      ? "bg-white/10 text-brand-deep-foreground border border-white/15"
      : tone === "rail"
        ? "bg-sidebar-accent text-sidebar-accent-foreground border border-sidebar-border"
        : "bg-primary/10 text-primary border border-primary/15";

  if (logoUrl && !broken) {
    return (
      <img
        data-testid="workspace-mark"
        src={logoUrl}
        alt={label || "شعار مساحة العمل"}
        className={cn("shrink-0 rounded-lg object-contain", box, tone === "dark" ? "bg-white/10 p-0.5" : "bg-white", className)}
        onError={() => setBroken(true)}
      />
    );
  }

  return (
    <span
      data-testid="workspace-mark"
      role="img"
      aria-label={label || "مساحة عمل"}
      title={label || undefined}
      className={cn("inline-flex shrink-0 items-center justify-center rounded-lg font-bold", box, skin, className)}
    >
      {initial}
    </span>
  );
}
