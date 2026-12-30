import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { latinDigits } from "@/lib/format";
import { cn } from "@/lib/utils";
import { TwoReadings } from "@app/components/TwoReadings";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { unbroken } from "@app/lib/unbroken";
import { saveCount } from "../api";
import { Box, TAP } from "../stocktake/parts";
import { FIELD } from "./parts";
import { useWords } from "./words";

/** The branch's first count of a product: before any of it leaves, or once some arrived. */
export function HowMany({ product, place: at, hint, onClose, onSaved }: { product: { id: string; name: string; name_en?: string | null; unit: string }; place: { id: string; name: string }; hint: string; onClose: () => void; onSaved: () => void }) {
  const { t, tf, name, place } = useWords();
  const { toast } = useToast();
  const [qty, setQty] = useState("");
  const n = readQuantity(qty, product.unit);
  const save = useMutation({
    mutationFn: () => saveCount({ warehouse_id: at.id, note: null, items: [{ product_id: product.id, qty: n!.toString() }] }),
    onSuccess: (r) => { if (r.items[0]?.status === "needs_approval") toast("error", t("العدد ده محتاج موافقة المدير.")); onSaved(); },
    onError: (e: Error) => toast("error", e.message),
  });
  const ok = n !== null && n.gte(0) && !save.isPending;
  return (
    <Box title={unbroken(name(product))} onClose={onClose} foot={<Button className={cn(TAP, "flex-1")} disabled={!ok} onClick={() => save.mutate()}>{t("سجّل")}</Button>}>
      <label className="grid gap-1.5 font-medium"><span>{tf("فيه كام دلوقتي في {place}؟", { place: place(at) })}</span>
        <Input className={FIELD} dir="ltr" inputMode="decimal" autoComplete="off" value={qty} onChange={(e) => setQty(latinDigits(e.target.value))} onKeyDown={(e) => { if (e.key === "Enter" && ok) save.mutate(); }} /></label>
      {readsTwoWays(qty, product.unit) && <TwoReadings typed={qty} unit={product.unit} onPick={setQty} className="mt-2" />}
      <p className="mt-2 text-[14px] text-muted-foreground">{hint}</p>
    </Box>
  );
}
