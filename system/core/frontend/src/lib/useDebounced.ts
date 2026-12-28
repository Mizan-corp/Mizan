import { useEffect, useState } from "react";

/** The value once it stops changing: a search waits for the typing to stop before asking the server. */
export function useDebounced(value: string, ms = 300): string {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
