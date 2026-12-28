// What the till says of a product nobody has priced: on the tap or the scan, and before paying, not once the
// customer has paid. The words are the server's own (sales/services/checks.py).
import { useAuth } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { chargingNothing, type Line, type PricedProduct } from "./lib";
import { NO_PRICE } from "./offlineTill";
import "./posStrings";

export function useNoPrice() {
  const { t, tf } = useErpText();
  const prices = useAuth((s) => s.can("inventory"));
  const reachable = useConnection((s) => s.reachable);
  const join = (names: string[]) => names.join(t("» و«"));
  const unpriced = (...names: string[]) => tf(!reachable ? NO_PRICE
    : prices ? "«{name}» لسه من غير سعر، فما ينفعش يتباع. حط له سعر من المنتجات الأول."
      : "«{name}» لسه من غير سعر، فما ينفعش يتباع. اطلب من المدير يحط له سعر من المنتجات.", { name: join(names) });
  return {
    unpriced,
    /** Why this cart can't be paid for yet, or null. */
    inCart<P extends PricedProduct & { name: string }>(cart: Line<P>[], mode: "retail" | "wholesale", override: boolean): string | null {
      const nothing = chargingNothing(cart, mode, override);
      if (nothing.unpriced.length) return unpriced(...nothing.unpriced);
      return nothing.free.length ? tf("«{name}» ما يتباعش بصفر. لو هدية، سيب سعره واعمل عليه خصم.", { name: join(nothing.free) }) : null;
    },
  };
}
