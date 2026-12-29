import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

/** GET /shifts/last-drawer: what an earlier shift left in the drawer this user opens on; no amount when nobody knows. */
export interface LeftInDrawer { amount: string | null; cashier_name: string | null; closed_at: string | null }

/** The opening cash box `id`: what is in the drawer from the last shift, until another amount is typed. Without a
 * connection it starts at 0. */
export function useOpeningCash(id: string, branchId: string | null | undefined) {
  const [typed, setTyped] = useState<string | null>(null);
  const { data } = useQuery({
    queryKey: ["shift", "left-in-drawer", branchId],
    queryFn: () => api.get<LeftInDrawer>("/shifts/last-drawer", { warehouse_id: branchId ?? undefined }),
    enabled: !!branchId,
    staleTime: 0,
    retry: false,
  });
  const left = data?.amount != null ? data : null;
  useEffect(() => setTyped(null), [branchId]);
  useEffect(() => {
    // It came while the box had the cursor: selected, so typing replaces it and isn't added to it.
    const box = document.getElementById(id);
    if (left && box === document.activeElement) (box as HTMLInputElement).select();
  }, [id, left]);
  return { amount: typed ?? left?.amount ?? "0", setAmount: setTyped, left };
}
