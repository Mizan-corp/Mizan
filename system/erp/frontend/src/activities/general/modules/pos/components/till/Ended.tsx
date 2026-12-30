import { LOCAL_SHIFT, useSaleQueue } from "@app/lib/saleSync";
import type { Till } from "../../hooks/useTill";
import { SavedSalesChips } from "../SavedSales";
import { SellingEnded } from "../SellingEnded";

/** The trial or the plan ended. What is left to do here: send what this device holds, in an open shift, and close the drawer.
 * `chips`: nothing else on the screen says what it holds. */
export function Ended({ till, chips = false }: { till: Till; chips?: boolean }) {
  const { shift, shiftMissing, canOpenShift, can, setQueueOpen, warehouseId } = till;
  // One made after the end waits for the renewal: a shift is no help to it.
  const waits = useSaleQueue().mine.some((s) => s.needs_shift && s.payload.warehouse_id === warehouseId);
  return (<>
    {chips && <div className="flex flex-wrap justify-center gap-2 empty:hidden"><SavedSalesChips onOpen={() => setQueueOpen(true)} /></div>}
    <SellingEnded canClose={can("shifts|shifts:own") && !!shift.data && shift.data.id !== LOCAL_SHIFT} canOpen={shiftMissing && canOpenShift && waits} />
  </>);
}
