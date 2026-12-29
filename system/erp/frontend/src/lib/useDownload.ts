import { useState } from "react";
import { downloadFile } from "./documents";
import { useErpText } from "./erpStrings";

/** What to say while the file is being made (a year of invoices takes seconds), and downloadFile. */
export function useDownload(): [string | undefined, typeof downloadFile] {
  const { en } = useErpText();
  const [making, setMaking] = useState(false);
  return [making ? (en ? "Preparing the file…" : "بنجهّز الملف…") : undefined, (...file) => {
    setMaking(true);
    return downloadFile(...file).finally(() => setMaking(false));
  }];
}
