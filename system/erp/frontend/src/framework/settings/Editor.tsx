import { useEffect, useState } from "react";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/kit/sheet";

const WIDE = "(min-width: 768px)";
const isWide = () => typeof matchMedia !== "function" || matchMedia(WIDE).matches;

/** What a page opens to change one thing of a list (a branch, a role): a dialog, and on a phone a sheet from the foot. */
export function Editor({ title, open, onClose, children }: { title: string; open: boolean; onClose: () => void; children: React.ReactNode }) {
  const [wide, setWide] = useState(isWide);
  useEffect(() => { if (open) setWide(isWide()); }, [open]);
  const change = (now: boolean) => { if (!now) onClose(); };
  return wide ? (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent className="max-h-[90dvh] gap-0 overflow-auto p-6 sm:max-w-[30rem]">
        <DialogHeader className="mb-4"><DialogTitle className="pe-8 text-lg font-semibold">{title}</DialogTitle></DialogHeader>
        {children}
      </DialogContent>
    </Dialog>
  ) : (
    <Sheet open={open} onOpenChange={change}>
      <SheetContent side="bottom" className="max-h-[92dvh] gap-0 overflow-auto rounded-t-xl pb-[env(safe-area-inset-bottom)]">
        <SheetHeader className="pb-4"><SheetTitle className="pe-8 text-lg font-semibold">{title}</SheetTitle></SheetHeader>
        <div className="px-4 pb-5">{children}</div>
      </SheetContent>
    </Sheet>
  );
}
