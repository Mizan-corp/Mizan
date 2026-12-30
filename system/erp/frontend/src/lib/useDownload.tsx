import { useState, type ReactNode } from "react";
import { ConfirmDialog } from "@/components/ui";
import { ApiError, downloadExport } from "@/lib/api";
import { showDocumentError } from "./documents";
import { useErpText } from "./erpStrings";

type Get = (cut: boolean) => Promise<void>;

/** Making a file: what to say meanwhile (a year of invoices takes seconds), `make`, and `asks`, to be rendered.
 * The server refuses a file that can't hold every line, in words that say how to get the rest (backend
 * framework/sheets.py); the user reads them, and `get` is called again with `cut` for what fits. */
export function useFile(): { making: string | undefined; make: (get: Get) => Promise<void>; asks: ReactNode } {
  const { en } = useErpText();
  const [making, setMaking] = useState(false);
  const [short, setShort] = useState<{ message: string; rows: string; get: Get } | null>(null);
  const run = (get: Get, cut: boolean) => {
    setMaking(true);
    return get(cut).catch((err: unknown) => {
      if (!(err instanceof ApiError) || err.code !== "file_too_long") return showDocumentError(err);
      setShort({ message: err.message, rows: (err.body as { rows: number }).rows.toLocaleString("en-US"), get });
    }).finally(() => setMaking(false));
  };
  return {
    making: making ? (en ? "Preparing the file…" : "بنجهّز الملف…") : undefined,
    make: (get) => run(get, false),
    asks: short && (
      <ConfirmDialog open danger={false} onClose={() => setShort(null)} onConfirm={() => { setShort(null); void run(short.get, true); }}
                     title={en ? "The file won’t hold every line" : "الملف مش هيشيل كل السطور"} message={short.message}
                     confirmLabel={en ? `Get ${short.rows} lines` : `هات ${short.rows} سطر`} />
    ),
  };
}

/** The same for a file the server makes. */
export function useDownload(): [string | undefined, typeof downloadExport, ReactNode] {
  const { making, make, asks } = useFile();
  return [making, (path, params, filename) => make((cut) => downloadExport(path, cut ? { ...params, cut: "true" } : params, filename)), asks];
}
