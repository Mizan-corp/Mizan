import { dateTime, moneyEGP } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import type { LeftInDrawer } from "../hooks/useOpeningCash";
import "../shiftStrings";

/** Where the amount in the opening cash box comes from. */
export function OpeningCashSource({ left }: { left: LeftInDrawer | null }) {
  const { tf } = useErpText();
  if (!left?.amount || !left.closed_at) return null;
  const said = { name: left.cashier_name ?? "", when: dateTime(left.closed_at), amount: moneyEGP(left.amount) };
  return (
    <p className="mt-1 text-xs leading-5 text-muted-foreground">
      {left.cashier_name ? tf("وردية {name} اللي اتقفلت {when} سابت {amount} في الدرج. عِدّه، ولو مختلف اكتب اللي لقيته.", said)
        : tf("الوردية اللي اتقفلت {when} سابت {amount} في الدرج. عِدّه، ولو مختلف اكتب اللي لقيته.", said)}
    </p>
  );
}
