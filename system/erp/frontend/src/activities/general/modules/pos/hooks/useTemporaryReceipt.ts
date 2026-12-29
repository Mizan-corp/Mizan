import { useQuery } from "@tanstack/react-query";
import { useToast } from "@/components/ui";
import { isReachable, remembered } from "@app/lib/connection";
import { receiptParams } from "@app/lib/documents";
import { useErpText } from "@app/lib/erpStrings";
import { type BlankReceipt, printTemporary, type Sold } from "../temporaryReceipt";

const FRESH_MS = 60 * 60_000;

/** The shop's receipt, kept on the device to print a sale made without a connection. `print` is null until the
 * device has one. `win`: a tab already opened inside the click. */
export function useTemporaryReceipt() {
  const { t } = useErpText();
  const { toast } = useToast();
  const { lang } = receiptParams();
  const { data: blank } = useQuery({
    queryKey: ["receipt-blank", lang], networkMode: "always", staleTime: () => (isReachable() ? FRESH_MS : 0), refetchInterval: FRESH_MS, retry: false,
    queryFn: () => remembered<BlankReceipt>("/sales/receipt/blank", { lang }),
  });
  if (!blank) return null;
  return (localId: string, receipt: Sold, win: Window | null = window.open("about:blank", "_blank")) => {
    if (win) void printTemporary(win, receipt, localId, blank);
    else toast("warning", t("المتصفح منع نافذة الطباعة. اسمح للموقع يفتح نوافذ، واطبع تاني."));
  };
}
