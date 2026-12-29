import { useErpText } from "@app/lib/erpStrings";
import "../posStrings";

/** What is wrong with the box `of`, under it. */
export function Under({ of, text, className = "" }: { of: string; text: string | null | undefined; className?: string }) {
  const { t } = useErpText();
  return text ? <p id={`${of}-wrong`} role="alert" className={`mt-1 text-xs font-medium text-destructive-ink ${className}`}>{t(text)}</p> : null;
}

/** The box's side of it. */
export const wrong = (of: string, text: string | null | undefined) =>
  ({ id: of, "aria-invalid": !!text || undefined, "aria-describedby": text ? `${of}-wrong` : undefined });

/** For the form around the boxes: a wrong one has a red edge. */
export const RED_WHEN_WRONG = "[&_[aria-invalid=true]]:border-destructive";
