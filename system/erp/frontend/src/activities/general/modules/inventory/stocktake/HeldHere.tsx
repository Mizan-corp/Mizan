// What this device still holds of someone who was signed in on it before: it can only be sent under their name.
import { useAuth } from "@/stores/auth";
import { Alert } from "./parts";
import { heldOfOthers, useQueue } from "./queue";
import { num, useWords } from "./words";

export function HeldHere({ stocktake }: { stocktake?: string }) {
  const { t, tf, names } = useWords();
  const me = useAuth((s) => s.user?.id ?? "");
  const entries = useQueue((q) => q.entries);
  return heldOfOthers(entries, me, stocktake).map((o) => (
    <Alert key={o.user_id}>{tf("على الجهاز ده عدّ لسه ما اتبعتش: {who} ({n}). هيتبعت لوحده لما حساب {who} يتفتح على الجهاز ده.", { who: names([o.name ?? t("حد تاني")]), n: num(o.waiting) })}</Alert>
  ));
}
