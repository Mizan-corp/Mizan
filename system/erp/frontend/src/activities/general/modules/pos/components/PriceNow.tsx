import { useState } from "react";
import { Button, Input, Modal } from "@/components/ui";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { useIssues } from "../hooks/useIssues";
import { moneyIssue, readAs } from "../money";
import "../posStrings";
import { Under, wrong } from "./Under";

/** The price of a product nobody has priced, written at the till by whoever may sell at another price. It is
 * this sale's price: the product itself stays without one. */
export function PriceNow({ name, onPrice, onClose }: { name: string; onPrice: (price: string) => void; onClose: () => void }) {
  const { t, tf } = useErpText();
  const [text, setText] = useState("");
  const form = useIssues({ price: moneyIssue(text, "اكتب سعر أكبر من صفر", true) });
  return (
    <Modal open onClose={onClose} title={tf("سعر «{name}»", { name })}>
      <form
        ref={form.form}
        noValidate
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (form.ready()) onPrice(readAs(text));
          else sound.error();
        }}
      >
        <p className="text-sm text-muted-foreground">{t("المنتج ده لسه من غير سعر. اللي هتكتبه للبيعة دي بس، وعشان يفضل، حطه في المنتجات.")}</p>
        {/* data-cart-number: a code scanned here closes this and is scanned as a product, not kept as a price. */}
        <Input autoFocus {...wrong("pos-price-now", form.said("price"))} data-cart-number="true" inputMode="decimal" autoComplete="off" dir="ltr" className="num text-center text-lg" aria-label={tf("سعر «{name}»", { name })}
          value={text} onChange={(e) => setText(e.target.value)} />
        <Under of="pos-price-now" text={form.said("price")} />
        <Button type="submit" className="w-full pointer-coarse:h-12">{t("ضيفه للفاتورة")}</Button>
      </form>
    </Modal>
  );
}
