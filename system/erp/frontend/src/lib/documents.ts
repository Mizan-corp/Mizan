// Printing and downloading a document, with its errors shown to the user (REP-18): openPrintDoc
// and downloadExport throw an ApiError whose message is a plain sentence; these show it as a toast.
import { toast } from "sonner";
import { ApiError, DocumentError, downloadExport, openPrintDoc } from "@/lib/api";
import { inWords, NOT_OPENED } from "@/lib/errorWords";
import { useI18nStore } from "@/i18n";

type Params = Record<string, string | number | undefined>;

export function documentErrorMessage(err: unknown): string {
  return err instanceof ApiError && err.message ? err.message : inWords(NOT_OPENED);
}

export function showDocumentError(err: unknown): void {
  toast.error(documentErrorMessage(err));
}

/** Open a print page or PDF in a new tab; a failure is a toast, never an unhandled rejection. */
export function printDocument(path: string, params?: Params): Promise<void> {
  return openPrintDoc(path, params).catch(showDocumentError);
}

/** The till's receipt of a sale or a return, in the screen's language: the server lays it out for the
 * roll in the printer settings and the tab opens the print dialog. */
export const receiptPath = (saleId: string) => `/sales/${saleId}/receipt`;
export const receiptParams = () => ({ lang: useI18nStore.getState().locale === "en" ? "en" : "ar" });
export function printReceipt(saleId: string): Promise<void> {
  return printDocument(receiptPath(saleId), receiptParams());
}

/** A sale's A4 document (an invoice, a quotation or a return), in the screen's language. */
export function printSale(saleId: string): Promise<void> {
  return printDocument(`/sales/${saleId}/document`, receiptParams());
}

/** Download a file (an export, a PDF); a failure is a toast. */
export function downloadFile(path: string, params?: Parameters<typeof downloadExport>[1], filename?: string): Promise<void> {
  return downloadExport(path, params, filename).catch(showDocumentError);
}

/** Calls that weren't given a handler (a print button calling openPrintDoc directly): their
 * DocumentError still reaches the user, once, instead of the console only. Other rejections are
 * left alone. */
export function installDocumentErrorHandler(target: Pick<Window, "addEventListener"> = window): void {
  target.addEventListener("unhandledrejection", (event: PromiseRejectionEvent) => {
    if (event.reason instanceof DocumentError) {
      event.preventDefault();
      showDocumentError(event.reason);
    }
  });
}
