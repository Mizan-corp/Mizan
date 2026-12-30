import { AnimatePresence, motion, MotionConfig, useReducedMotion } from "motion/react";
import { AlertTriangle, CheckCircle2, Info, Inbox, X, XCircle } from "lucide-react";
import * as React from "react";
import {
  createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState,
  type ReactNode,
} from "react";
import { EDGE } from "@/components/kit/button";
import { spring } from "@/components/motion";
import { useTranslation } from "@/i18n";
import { sound } from "@/lib/sound";
import { cn } from "@/lib/utils";

/* Legacy kit — visually identical to components/kit (shadcn v4).
   Kept for the not-yet-migrated screens; same API, kit styling. */

export function Spinner({ className = "" }: { className?: string }) {
  const { t } = useTranslation();
  return (
    <span
      className={`inline-block h-4 w-4 animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
      aria-label={t("common.loadingShort")}
    />
  );
}

export function Button({
  variant = "default",
  className = "",
  children,
  size,
  asChild,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "default" | "ghost" | "danger" | "destructive" | "outline";
  size?: "default" | "sm" | "lg" | "icon" | string;
  asChild?: boolean;
}) {
  const normalizedVariant = variant === "destructive" ? "danger" : variant;
  const styles = {
    default: "bg-primary text-primary-foreground shadow-xs hover:bg-primary-hover",
    ghost: "hover:bg-accent hover:text-accent-foreground",
    danger: "bg-destructive text-destructive-foreground shadow-xs hover:bg-destructive/90",
    outline: `border ${EDGE} bg-card shadow-xs hover:bg-accent hover:text-accent-foreground`,
  }[normalizedVariant];

  const sizeStyle = size === "sm" ? "h-8 px-3 text-xs" : size === "lg" ? "h-10 px-6 text-base" : "";

  if (asChild && React.isValidElement(children)) {
    return React.cloneElement(children as React.ReactElement<any>, {
      className: `${styles} ${sizeStyle} ${className} ${(children.props as any).className || ""}`,
      ...props,
    });
  }

  return (
    <motion.button
      whileTap={{ scale: 0.97 }}
      transition={{ duration: 0.08 }}
      className={`inline-flex h-9 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-md px-4 text-sm font-medium transition-all outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40 disabled:pointer-events-none disabled:opacity-50 pointer-coarse:min-h-11 pointer-coarse:min-w-11 ${styles} ${sizeStyle} ${className}`}
      {...(props as React.ComponentProps<typeof motion.button>)}
    >
      {children}
    </motion.button>
  );
}

// A className adds to the base look (it used to replace it, leaving such inputs unstyled).
export function Input({ ref, className, ...props }: React.InputHTMLAttributes<HTMLInputElement> & { ref?: React.Ref<HTMLInputElement> }) {
  return (
    <input
      ref={ref}
      className={cn("flex h-9 w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-sm shadow-xs transition-[color,box-shadow] outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 disabled:opacity-50", className)}
      {...props}
    />
  );
}

export function Select({ className, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn("flex h-9 w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-sm shadow-xs transition-[color,box-shadow] outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/30 disabled:opacity-50", className)}
      {...props}
    />
  );
}

export function Card({ className = "", children, hover = false }: { className?: string; children: ReactNode; hover?: boolean }) {
  return (
    <div
      className={`rounded-xl border border-line bg-card text-card-foreground shadow-xs transition-shadow ${
        hover ? "hover:border-primary/40 hover:shadow-md" : ""
      } ${className}`}
    >
      {children}
    </div>
  );
}

export function Badge({ tone = "muted", children }: { tone?: "muted" | "success" | "warning" | "danger" | "brand"; children: ReactNode }) {
  const tones = {
    muted: "bg-secondary text-secondary-foreground",
    success: "bg-success text-success-foreground",
    warning: "bg-warning text-warning-foreground",
    danger: "bg-destructive text-destructive-foreground",
    brand: "bg-primary text-primary-foreground",
  }[tone];
  return <span className={`inline-flex items-center justify-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium whitespace-nowrap ${tones}`}>{children}</span>;
}

export function Modal({
  open,
  onClose,
  title,
  children,
  wide = false,
  mustRead = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  wide?: boolean;
  /** Closed by its own button only: no X, and a click outside leaves it open. */
  mustRead?: boolean;
}) {
  const { t } = useTranslation();
  const still = useReducedMotion(); // MotionConfig alone would show it out of place for a frame, then jump
  useEffect(() => {
    if (!open) return;
    const originalOverflow = document.body.style.overflow;
    const originalPaddingRight = document.body.style.paddingRight;
    const scrollbarWidth = window.innerWidth - document.documentElement.clientWidth;
    if (scrollbarWidth > 0) {
      document.body.style.paddingRight = `${scrollbarWidth}px`;
    }
    document.body.style.overflow = "hidden";

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = originalOverflow;
      document.body.style.paddingRight = originalPaddingRight;
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-3 sm:p-4 backdrop-blur-[2px] overscroll-contain"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.15 }}
          onMouseDown={(e) => {
            if (e.target !== e.currentTarget) return;
            if (mustRead) {
              e.preventDefault(); // the focus stays on its button, for Enter
              return;
            }
            sound.click();
            onClose();
          }}
        >
          <motion.div
            className={`flex max-h-[90vh] sm:max-h-[85vh] w-full flex-col rounded-2xl border border-line bg-card text-card-foreground shadow-2xl overflow-hidden ${
              wide ? "max-w-3xl" : "max-w-lg"
            }`}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            initial={still ? { opacity: 0 } : { opacity: 0, scale: 0.96, y: 10 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={still ? { opacity: 0 } : { opacity: 0, scale: 0.97, y: 6 }}
            transition={spring}
          >
            {/* Pinned Sticky Header */}
            <div className="shrink-0 flex items-center justify-between border-b border-border/70 px-5 py-3.5 bg-card">
              <h2 className="text-base sm:text-lg font-semibold tracking-tight text-foreground">{title}</h2>
              {!mustRead && (
                <button
                  type="button"
                  onClick={() => {
                    sound.click();
                    onClose();
                  }}
                  aria-label={t("common.closeWindow")}
                  className="tactile-btn flex size-8 shrink-0 items-center justify-center rounded-lg text-muted-foreground transition-colors hover:bg-accent hover:text-accent-foreground active:scale-95 pointer-coarse:-my-1.5 pointer-coarse:-me-1.5 pointer-coarse:size-11"
                >
                  <X size={18} />
                </button>
              )}
            </div>
            {/* Scrollable Modal Content */}
            <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-5 py-4">
              {children}
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/** Two buttons side by side; one above the other when their words don't fit, and on more lines past the full width. */
const HOLDS_ITS_WORDS = "flex-1 h-auto! min-h-10 min-w-fit! max-w-full py-2 whitespace-normal!";

/** Accessible confirmation dialog — replaces window.confirm. */
export function ConfirmDialog({
  open,
  onConfirm,
  onClose,
  title,
  message,
  confirmLabel,
  danger = true,
  backLabel,
  error,
}: {
  open: boolean;
  onConfirm: () => void;
  onClose: () => void;
  title: string;
  message: string;
  confirmLabel?: string;
  danger?: boolean;
  /** What leaves without doing it, where "Cancel" would read as the act itself. */
  backLabel?: string;
  /** Why it was refused, in place of the message: the way out is then the only button. */
  error?: string;
}) {
  const { t } = useTranslation();
  return (
    <Modal open={open} onClose={onClose} title={title}>
      <div className="space-y-4">
        {error ? <ErrorBox message={error} /> : <p className="text-sm text-muted-foreground leading-relaxed">{message}</p>}
        <div className="flex flex-wrap gap-2.5 pt-2">
          {!error && (
            <Button
              variant={danger ? "danger" : "default"}
              className={`${HOLDS_ITS_WORDS} font-bold`}
              onClick={() => {
                sound.click();
                onConfirm();
              }}
            >
              {confirmLabel ?? t("common.confirm")}
            </Button>
          )}
          <Button
            key={error ? "refused" : "asked"}
            autoFocus={!!error}
            variant={error ? "outline" : "ghost"}
            className={`${HOLDS_ITS_WORDS} font-medium`}
            onClick={() => {
              sound.click();
              onClose();
            }}
          >
            {backLabel ?? t("common.cancel")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function Empty({ text, hint, icon, action }: { text: string; hint?: string; icon?: ReactNode; action?: ReactNode }) {
  return (
    <div className="grid place-items-center gap-2 rounded-xl border border-dashed border-line p-12 text-center">
      <span className="text-muted-foreground/60">{icon ?? <Inbox className="size-10" strokeWidth={1.25} />}</span>
      <p className="font-medium text-muted-foreground">{text}</p>
      {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  const { t } = useTranslation();
  return (
    <motion.div
      initial={{ opacity: 0, y: -4 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex items-center justify-between gap-4 rounded-xl border border-destructive/30 bg-destructive/10 p-4 text-sm text-destructive-ink"
      role="alert"
    >
      <span className="flex items-center gap-2"><XCircle size={16} className="shrink-0" /> {message}</span>
      {onRetry && (
        <Button variant="outline" onClick={onRetry}>
          {t("common.retry")}
        </Button>
      )}
    </motion.div>
  );
}

/* ── Toasts ─────────────────────────────────────────────── */

type ToastKind = "success" | "error" | "warning" | "info";
interface Toast { id: number; kind: ToastKind; message: string }

/** Solid: a message may lie over a window's dark layer, which would show through a tint alone and hide the words. */
const TINTED = "bg-[color-mix(in_srgb,var(--tint)_15%,var(--card))] dark:bg-[color-mix(in_srgb,var(--tint)_20%,var(--card))] dark:text-[color-mix(in_srgb,var(--tint)_60%,white)]";
const TOAST_LOOK: Record<ToastKind, string> = {
  success: `border-success/30 text-success-ink [--tint:var(--success)] ${TINTED}`,
  error: `border-destructive/30 text-destructive-ink [--tint:var(--destructive)] ${TINTED}`,
  warning: `border-warning/40 text-warning-ink [--tint:var(--warning)] ${TINTED}`,
  info: "border-border/80 bg-popover text-popover-foreground",
};

const ToastCtx = createContext<{ toast: (kind: ToastKind, message: string) => void }>({ toast: () => {} });
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const { t: tr } = useTranslation();
  const still = useReducedMotion();
  const [toasts, setToasts] = useState<Toast[]>([]);
  // The messages' timers go with the page, and an answer that comes after it closed has nowhere to be shown.
  const [timers] = useState(() => new Set<ReturnType<typeof setTimeout>>());
  const closed = useRef(false);
  useLayoutEffect(() => {
    closed.current = false;
    return () => {
      closed.current = true;
      timers.forEach(clearTimeout);
      timers.clear();
    };
  }, [timers]);
  const toast = useCallback((kind: ToastKind, message: string) => {
    if (closed.current) return;
    if (kind === "success") {
      sound.success();
    } else if (kind === "error") {
      sound.error();
    } else if (kind === "warning") {
      sound.warning();
    } else {
      sound.click();
    }

    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, kind, message }]);
    const timer = setTimeout(() => {
      timers.delete(timer);
      setToasts((t) => t.filter((x) => x.id !== id));
    }, kind === "error" ? 6000 : 3500);
    timers.add(timer);
  }, [timers]);

  return (
    // One place for the whole app: a device that asks for less motion gets fades only; our CSS rule doesn't reach motion/react.
    <MotionConfig reducedMotion="user"><ToastCtx.Provider value={{ toast }}>
      {children}
      <div className="pointer-events-none fixed inset-x-0 top-4 z-[60] flex flex-col items-center gap-2 px-4" aria-live="polite">
        <AnimatePresence>
          {toasts.map((t) => (
            <motion.div
              key={t.id}
              initial={still ? { opacity: 0 } : { opacity: 0, y: -16, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={still ? { opacity: 0 } : { opacity: 0, y: -10, scale: 0.98 }}
              transition={spring}
              onClick={() => {
                sound.click();
                setToasts((all) => all.filter((x) => x.id !== t.id));
              }}
              role="status"
              className={`pointer-events-auto flex max-w-md items-center gap-2.5 rounded-xl border px-4 py-3 text-sm font-medium shadow-xl cursor-pointer transition-all hover:scale-[1.01] active:scale-[0.99] ${TOAST_LOOK[t.kind]}`}
            >
              {t.kind === "success" ? <CheckCircle2 size={16} className="shrink-0" /> : t.kind === "error" ? <XCircle size={16} className="shrink-0" /> : t.kind === "warning" ? <AlertTriangle size={16} className="shrink-0" /> : <Info size={16} className="shrink-0" />}
              <span className="flex-1 leading-snug">{t.message}</span>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  sound.click();
                  setToasts((all) => all.filter((x) => x.id !== t.id));
                }}
                className="opacity-60 hover:opacity-100 p-1 rounded-md transition"
                aria-label={tr("common.closeAlert")}
              >
                <X size={14} />
              </button>
            </motion.div>
          ))}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider></MotionConfig>
  );
}
