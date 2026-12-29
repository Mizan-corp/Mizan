import { useState } from "react";
import { downloadFile } from "./documents";

/** downloadFile, and whether the file is still being made: a year of invoices takes seconds. */
export function useDownload(): [boolean, typeof downloadFile] {
  const [making, setMaking] = useState(false);
  return [making, (...file) => {
    setMaking(true);
    return downloadFile(...file).finally(() => setMaking(false));
  }];
}
