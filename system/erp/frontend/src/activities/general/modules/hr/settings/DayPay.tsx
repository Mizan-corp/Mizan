import type { SettingsViewProps } from "@app/framework/settings/types";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { readAmount } from "@/lib/format";
import { useText } from "../strings";

const SALARY = 6000;

/** What a day is worth by the days typed above, worked out as the payroll does. Nothing while they can't be read. */
export default function DayPay({ values }: SettingsViewProps) {
  const { L } = useText();
  const currency = useCurrency();
  const days = readAmount(String(values["hr.days_in_month"] ?? ""));
  if (!days?.isInteger() || days.lt(1) || days.gt(31)) return null;
  const sum = [L(`مرتب ${moneyIn(SALARY, currency)}`, `${moneyIn(SALARY, currency)} salary`), L(`${days} يوم`, `${days} days`)].join(" ÷ ");
  return <p className="px-1 text-sm text-muted-foreground">{sum} = <strong className="font-semibold text-foreground">{moneyIn(SALARY / days.toNumber(), currency)}</strong> {L("في اليوم", "a day")}</p>;
}
