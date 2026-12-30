// Cancelling something the kitchen has: how many of it, and why.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Input, Modal, Spinner, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { qty } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { newLocalId } from "@app/lib/offline";
import { LATE } from "@app/platform/printing/api";
import { type Order, type OrderLine, ordersApi } from "../ordersApi";
import { useLineWords } from "./orderParts";
import { Stepper } from "./setupParts";
import { ORDER_WORDS } from "../orderStrings";

const WHY = ["غيّروا رأيهم", "اتأخر", "اتكتب غلط", "خلص"];

export function CancelLine({ order, line, onDone, onClose }: { order: Order; line: OrderLine; onDone: () => Promise<unknown>; onClose: () => void }) {
  const { t, tf } = useErpText(ORDER_WORDS);
  const words = useLineWords();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [id] = useState(newLocalId);
  const all = Number(line.qty);
  const [many, setMany] = useState(all);
  const [why, setWhy] = useState("");
  const cancel = useMutation({
    mutationFn: () => ordersApi.cancel(order.id, line.id, { id, qty: String(many), reason: why.trim() }),
    onSuccess: async () => { void qc.invalidateQueries({ queryKey: LATE }); await onDone(); onClose(); },
    onError: (e) => toast("error", (e as Error).message),
  });
  return (
    <Modal open onClose={onClose} title={tf("تلغي {name}؟", { name: words.dish(line) })}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (why.trim().length > 1) cancel.mutate(); }}>
        {all > 1 && Number.isInteger(all) && (
          <div className="flex items-center justify-between gap-3">
            <span className="font-medium">{tf("كام واحد من {n}؟", { n: qty(all) })}</span>
            <Stepper value={many} onChange={setMany} min={1} max={all} less={t("قلّل")} more={t("زوّد")} label={t("العدد")} />
          </div>
        )}
        <div className="flex flex-col gap-2">
          <span id="why" className="font-medium">{t("ليه؟")}</span>
          <div className="grid grid-cols-2 gap-2">
            {WHY.map((w) => (
              <button key={w} type="button" aria-pressed={why === t(w)} onClick={() => setWhy(t(w))}
                      className={cn("min-h-11 rounded-lg border px-3 py-1.5 leading-tight font-medium", why === t(w) ? "border-primary bg-primary/8 text-primary" : "border-input hover:border-primary/50")}>{t(w)}</button>
            ))}
          </div>
          <Input aria-labelledby="why" dir="auto" className="h-11" maxLength={200} value={why} placeholder={t("أو اكتب السبب")} onChange={(e) => setWhy(e.target.value)} />
        </div>
        <p className="text-sm text-muted-foreground">{t("بيتسجل باسمك، والمطبخ بيعرف لو لسه بيجهزه.")}</p>
        <Button type="submit" variant="danger" className="h-12 text-base" disabled={why.trim().length < 2 || cancel.isPending}>{cancel.isPending && <Spinner />}{t("الغيه")}</Button>
      </form>
    </Modal>
  );
}
