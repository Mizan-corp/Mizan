// The pieces stocktaking's screens share.
import { type ReactNode, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft, ArrowRight, CircleAlert, X } from "lucide-react";
import { Button, buttonVariants } from "@/components/kit/button";
import { Dialog, DialogClose, DialogContent, DialogTitle } from "@/components/kit/dialog";
import { Skeleton } from "@/components/kit/skeleton";
import { cn } from "@/lib/utils";
import { useTenantNav } from "@app/lib/tenant";
import { asCode } from "./tally";
import { num, useWords } from "./words";

/** Big enough for a thumb on a phone, the kit's own height on a desk. */
export const TAP = "h-12 px-4 text-[15px] md:h-10 md:text-sm";
export const SMALL = "h-10 px-3.5 md:h-9";

export function GoTo({ to, primary, className, children }: { to: string; primary?: boolean; className?: string; children: ReactNode }) {
  const { tenantTo } = useTenantNav();
  return <Link to={tenantTo(to)} className={cn(buttonVariants({ variant: primary ? "default" : "outline" }), TAP, className)}>{children}</Link>;
}

/** The top of a screen one goes into: back, the title, and what stands beside it. */
export function Head({ back, title, sub, children }: { back: string; title: string; sub?: ReactNode; children?: ReactNode }) {
  const { t, en } = useWords();
  const { tenantTo } = useTenantNav();
  const Icon = en ? ArrowLeft : ArrowRight;
  return (
    <header className="flex items-center gap-2">
      <Link to={tenantTo(back)} aria-label={t("رجوع")} className="-ms-2 grid size-11 shrink-0 place-items-center rounded-lg hover:bg-card"><Icon className="size-5" aria-hidden /></Link>
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-lg font-semibold leading-snug md:text-xl">{title}</h1>
        {sub && <p className="truncate text-[13px] text-muted-foreground">{sub}</p>}
      </div>
      {children}
    </header>
  );
}

export function Panel({ title, side, children, tone, className }: { title?: ReactNode; side?: ReactNode; children: ReactNode; tone?: "ask"; className?: string }) {
  return (
    <section className={cn("overflow-hidden rounded-xl border bg-card", tone === "ask" ? "border-warning/60" : "border-line", className)}>
      {title && (
        <header className={cn("flex items-center justify-between gap-3 border-b px-4 py-3 md:px-5", tone === "ask" ? "border-warning/40 bg-warning/10 text-warning-ink" : "border-line")}>
          <h2 className="flex items-center gap-2 text-[15px] font-semibold">{title}</h2>
          {side && <span className="shrink-0 text-[13px] text-muted-foreground">{side}</span>}
        </header>
      )}
      {children}
    </section>
  );
}
export const PAD = "px-4 py-3.5 md:px-5";
export const ROW = "border-line [&+&]:border-t";

export function Meter({ n, of }: { n: number; of: number }) {
  return <span aria-hidden className="block h-1.5 overflow-hidden rounded-full bg-muted"><span className="block h-full rounded-full bg-primary" style={{ width: `${of ? Math.min(100, (n / of) * 100) : 0}%` }} /></span>;
}

export const Num = ({ children, className }: { children: string | number; className?: string }) => <bdi dir="ltr" className={cn("tabular-nums", className)}>{num(children)}</bdi>;
/** A change, with its sign: a real minus, and on the left in both directions. */
export function Signed({ value }: { value: string | number }) {
  const n = Number(value);
  return <bdi dir="ltr" className="tabular-nums">{n < 0 ? "−" : n > 0 ? "+" : ""}{num(Math.abs(n))}</bdi>;
}
export function SignedMoney({ value }: { value: string | number }) {
  const { money } = useWords();
  const n = Number(value), [amount, pound] = money(Math.abs(n)).split(" ");
  return <span className="whitespace-nowrap"><bdi dir="ltr" className="tabular-nums">{n < 0 ? "−" : n > 0 ? "+" : ""}{amount}</bdi> {pound}</span>;
}

export function Sum({ label, n, tone, strong, children }: { label: string; n?: number; tone?: string; strong?: boolean; children: ReactNode }) {
  const { items } = useWords();
  return (
    <div className={cn(ROW, "flex items-baseline justify-between gap-3 px-4 py-2.5 md:px-5", strong && "bg-background")}>
      <dt>{label} {n !== undefined && <small className="text-[13px] text-muted-foreground">{items(n)}</small>}</dt><dd className={cn("text-end font-semibold", tone, strong && "text-[15px]")}>{children}</dd>
    </div>
  );
}

/** The main button, at the thumb on a phone; on a desk it sits where the page puts it. */
/** A page with a foot fills the phone's screen, so the foot is always at the bottom of it. */
export const PAGE = "flex min-h-[calc(100dvh-80px)] flex-col gap-4 *:min-w-0 md:mx-auto md:w-full lg:min-h-0";
export const FOOT = "sticky bottom-0 z-20 -mx-4 -mb-6 mt-auto flex gap-2 border-t border-line bg-background px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))] md:border-t-0";

export function Waiting({ boxes }: { boxes: string[] }) {
  return <div className="grid gap-4" aria-busy="true">{boxes.map((b, i) => <Skeleton key={i} className={cn("w-full rounded-xl", b)} />)}</div>;
}

export function Failed({ title, message, onRetry, back }: { title: string; message: string; onRetry: () => void; back?: string }) {
  const { t } = useWords();
  return (
    <Notice icon={<CircleAlert className="size-8" aria-hidden />} title={title} text={message}>
      <Button className={TAP} onClick={onRetry}>{t("جرّب تاني")}</Button>
      {back && <GoTo to={back}>{t("ارجع للجرد")}</GoTo>}
    </Notice>
  );
}

export function Notice({ icon, title, text, children }: { icon: ReactNode; title: string; text?: ReactNode; children?: ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-card px-5 py-7 md:max-w-2xl md:px-7">
      <span className="text-primary">{icon}</span>
      <h2 className="mt-3 text-base font-semibold">{title}</h2>
      {text && <div className="mt-1.5 max-w-prose text-[15px] leading-relaxed text-muted-foreground md:text-sm">{text}</div>}
      {children && <div className="mt-4 flex flex-wrap gap-2">{children}</div>}
    </section>
  );
}

/** A box over the page; from the bottom on a phone. `focus` picks what is ready for typing: never the
 * main button, which a barcode reader's Enter would press. */
export function Box({ title, onClose, children, foot, tall }: { title: ReactNode; onClose: () => void; children: ReactNode; foot?: ReactNode; tall?: boolean }) {
  const { t } = useWords();
  const body = useRef<HTMLDivElement>(null);
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent showCloseButton={false} initialFocus={() => body.current?.querySelector<HTMLElement>("input:not([type=checkbox])") ?? body.current}
        className={cn("top-auto bottom-0 flex max-h-[88dvh] max-w-full translate-y-0 flex-col gap-0 rounded-b-none p-0 sm:top-1/2 sm:bottom-auto sm:max-w-md sm:-translate-y-1/2 sm:rounded-b-xl", tall && "h-[80dvh] sm:h-[min(620px,88dvh)]")}>
        <div className="flex items-start gap-3 px-5 pt-4 pb-2">
          <DialogTitle className="min-w-0 flex-1 text-base font-semibold leading-relaxed [overflow-wrap:anywhere]">{title}</DialogTitle>
          <DialogClose className="-me-2 grid size-10 shrink-0 place-items-center rounded-lg hover:bg-background" aria-label={t("اقفل")}><X className="size-5" aria-hidden /></DialogClose>
        </div>
        <div ref={body} tabIndex={-1} className="min-h-0 flex-1 overflow-y-auto px-5 pb-4 text-[15px] leading-relaxed outline-none md:text-sm">{children}</div>
        {foot && <div className="flex flex-wrap gap-2 border-t border-line px-5 pt-3 pb-[max(16px,env(safe-area-inset-bottom))]">{foot}</div>}
      </DialogContent>
    </Dialog>
  );
}

/** A barcode reader types a code within milliseconds and ends with Enter. This hears it wherever the
 * focus is, except in a field, which gets what is typed into it and decides for itself. */
export function useReader(onScan: (code: string) => void, enabled = true) {
  const hear = useRef(onScan);
  hear.current = onScan;
  useEffect(() => {
    if (!enabled) return;
    let typed = "", at = 0;
    const key = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement | null)?.closest?.("input, textarea, select, [contenteditable=true]")) return;
      const now = performance.now();
      if (now - at > 80) typed = "";
      at = now;
      if (e.key === "Enter" && typed.length >= 3) {
        e.preventDefault(); // it would press the button the focus is on
        e.stopPropagation();
        hear.current(asCode(typed));
        typed = "";
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) typed += e.key;
    };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [enabled]);
}
