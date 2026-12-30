import { X } from "lucide-react";
import type { ReactNode } from "react";

import { Sheet, SheetClose, SheetContent, SheetTitle } from "@/components/kit/sheet";
import { useErpText } from "@app/lib/erpStrings";
import "../../tillStrings";

/** What opens over the sale on a phone: from the bottom, where the thumb is. */
export function TillSheet({ open, onClose, title, children, foot }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; foot?: ReactNode }) {
  const { t } = useErpText();
  return (
    <Sheet open={open} onOpenChange={(now) => { if (!now) onClose(); }}>
      <SheetContent side="bottom" showCloseButton={false} className="mx-auto max-h-[94svh] max-w-xl gap-0 rounded-t-3xl text-base data-[side=bottom]:border-t-0">
        <header className="flex flex-none items-center gap-2 ps-5 pe-2 pt-2 pb-1">
          <SheetTitle className="min-w-0 flex-1 text-lg leading-snug font-bold">{title}</SheetTitle>
          <SheetClose render={<button type="button" aria-label={t("اقفل")} className="grid size-12 shrink-0 place-items-center rounded-xl hover:bg-secondary" />}><X className="size-5.5" aria-hidden /></SheetClose>
        </header>
        <div className="flex min-h-0 flex-1 flex-col overflow-y-auto bg-inherit px-5 pb-[max(1rem,env(safe-area-inset-bottom))]">{children}</div>
        {foot && <footer className="flex flex-none gap-2.5 border-t border-line px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">{foot}</footer>}
      </SheetContent>
    </Sheet>
  );
}
