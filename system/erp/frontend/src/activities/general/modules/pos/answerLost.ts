import { ApiError } from "@/lib/api";
import type { useErpText } from "@app/lib/erpStrings";
import "./posStrings";

/** A sale was sent, its answer never came, and this device can't keep it: pressing the same button again is safe. */
export class AnswerLost extends ApiError {
  constructor() { super(0, "the sale's answer was lost"); }
}

/** Why the sale isn't recorded, over the `button` that records it: when it is to be pressed again, it is named as it is written there. */
export const whyNot = (e: unknown, button: string, { tf }: Pick<ReturnType<typeof useErpText>, "tf">): string =>
  (e instanceof AnswerLost ? tf("النت قطع قبل ما رقم الفاتورة يظهر. ماتقفلش الصفحة ودوس «{button}» تاني: مش هتتسجّل مرتين.", { button }) : (e as Error).message);
