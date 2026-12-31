// A shift's cash that its closing put in somebody's name, who says he never received it, and that the owner made a shortage
// (services/shortages.py). Said on the payroll page, for whoever decides, and in the HR log beside the decision.
import { money } from "@/lib/format";
import type { Say } from "./strings";

export interface Held {
  names: { name: string; amount: string }[];
  /** All of it is in the line's own amount: nobody decided about it before. */
  within: boolean;
}

/** A sentence for each name, in pieces: every second one, the amount, the name and the answer, stays in one piece on a phone. */
export const heldSays = (held: Held, L: Say): string[][] => held.names.map(({ name, amount }) => [
  held.within ? L("منه ", "") : "", money(amount),
  held.within ? L(" اتكتبت مع ", " of it was written as with ") : L(" من فلوس الوردية اتكتبت مع ", " of the shift's cash was written as with "),
  L(`\u2068${name}\u2069،`, `\u2068${name}\u2069,`), L(" والرد كان ", " who answered "), L("«ما استلمتهاش».", "“I didn't receive it”."),
]);
