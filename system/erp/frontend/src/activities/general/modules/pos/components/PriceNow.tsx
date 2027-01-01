import { useState } from "react";
import { Button, Input, Modal } from "@/components/ui";
import { D, money } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import type { Till } from "../hooks/useTill";
import { useIssues } from "../hooks/useIssues";
import { listedPrice } from "../lib";
import { moneyIssue, readAs, readMoney } from "../money";
import "../posStrings";
import { Under, wrong } from "./Under";

/** What is being sold costs this time, asked before it goes in the sale: a service that starts from its price, from that
 * up (below it only for whoever may sell at another price); or a product nobody has priced, by the same people, which
 * itself stays without one. */
export function PriceNow({ till }: { till: Pick<Till, "priceNow" | "setPriceNow" | "givePrice" | "mode" | "override"> }) {
  const { t, tf } = useErpText();
  const { product, line, price, has } = till.priceNow!;
  const from = product.price_from ? listedPrice(product, till.mode) : null;
  const [text, setText] = useState(price ?? (from ? from.toString() : ""));
  const typed = readMoney(text).amount;
  const low = from && typed && typed.lt(from) && !till.override;
  const form = useIssues({
    price: moneyIssue(text, "اكتب سعر أكبر من صفر", true) ?? (low ? { text: tf("بتبدأ من {price}. السعر الأقل من كده محتاج صلاحية.", { price: money(from) }) } : null),
  });
  const title = tf("سعر «{name}»", { name: product.name });
  return (
    <Modal open onClose={() => till.setPriceNow(null)} title={title}>
      <form
        ref={form.form}
        noValidate
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (form.ready()) till.givePrice(readAs(text));
          else sound.error();
        }}
      >
        <p className="text-sm text-muted-foreground">
          {from ? tf("بتبدأ من {price}. اكتب هتتحسب بكام المرة دي.", { price: money(from) })
            : t("المنتج ده لسه من غير سعر. اللي هتكتبه للبيعة دي بس، وعشان يفضل، حطه في المنتجات.")}
        </p>
        {has && <p className="text-sm font-medium">
          {tf("موجودة في الفاتورة: {qty} بسعر {price}. اللي هتكتبه هيتحسب لكل واحدة فيهم. لو دي بسعر تاني، اعملها في فاتورة لوحدها.", { qty: has, price: money(D(price!)) })}
        </p>}
        {/* data-cart-number: a code scanned here closes this and is scanned as a product, not kept as a price. */}
        <Input autoFocus onFocus={(e) => e.target.select()} {...wrong("pos-price-now", form.said("price"))} data-cart-number="true" inputMode="decimal" autoComplete="off" dir="ltr"
          className="num text-center text-lg" aria-label={title} value={text} onChange={(e) => setText(e.target.value)} />
        <Under of="pos-price-now" text={form.said("price")} />
        <Button type="submit" className="w-full pointer-coarse:h-12">{t(line ? "خلّي السعر كده" : "ضيفه للفاتورة")}</Button>
      </form>
    </Modal>
  );
}
