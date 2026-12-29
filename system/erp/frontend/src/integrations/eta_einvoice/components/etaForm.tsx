/** What the e-receipt's two set-up pages share: a labelled field, and a change the server answers with
 * the page's data as it is after it. */
import { useId, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, isUnreachable } from "@/lib/api";

export const SETUP_KEY = ["eta-setup"];
export const CODES_KEY = ["eta-codes"];
export const PRODUCTS_KEY = ["eta-products"];

const OFFLINE = {
  ar: "مفيش اتصال بالسيرفر. اللي كتبته لسه موجود، جرّب تاني.",
  en: "Can't reach the server. What you wrote is still here, try again.",
};

/** `key`: what the answer replaces; `also`: what must be read again. */
export function useEtaChange<T>(key: string[], lang: "ar" | "en", also: string[][] = []) {
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: ({ method, path, body }: { method: "put" | "post" | "delete"; path: string; body?: object }) => {
      const url = `/eta/${path}?lang=${lang}`;
      return method === "delete" ? api.del<T>(url) : api[method]<T>(url, body);
    },
    onSuccess: (data) => {
      qc.setQueryData(key, data);
      for (const k of also) void qc.invalidateQueries({ queryKey: k });
    },
  });
  const problem = m.isError ? (isUnreachable(m.error) ? OFFLINE[lang] : (m.error as Error).message) : null;
  return { run: m.mutate, busy: m.isPending, reset: m.reset, problem: problem && <p role="alert" className="m-0 text-sm text-destructive-ink">{problem}</p> };
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: (p: { id: string; "aria-describedby"?: string }) => ReactNode }) {
  const id = useId();
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="mb-1 block text-xs font-semibold text-foreground">{label}</label>
      {children({ id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <p id={`${id}-hint`} className="m-0 mt-1 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}
