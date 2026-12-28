import { useEffect, useState } from "react";
import { Button } from "@/components/kit/button";
import { writeWhen } from "@app/framework/stages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import "./messageStrings";

/** The customer's last answer to being messaged about their orders and devices (platform/messaging). */
export type Consent = { agreed: boolean; source: "checkout" | "counter" | "team"; by: string | null; at: string };

/** Whether the customer wants the shop's messages, and what they told the team since. `consent` is null
 * when nobody asked; without `save` it only reads. */
export default function MessageConsent({ consent, save }: { consent: Consent | null; save?: (agreed: boolean) => Promise<Consent> }) {
  const lang = useUILang();
  const [now, setNow] = useState(consent);
  const [state, setState] = useState<"idle" | "busy" | "failed">("idle");
  useEffect(() => setNow(consent), [consent]);

  const answer = async (agreed: boolean) => {
    if (!save || state === "busy") return;
    setState("busy");
    try {
      setNow(await save(agreed));
      setState("idle");
    } catch {
      setState("failed");
    }
  };
  const when = now ? writeWhen(now.at, lang === "en" ? "en" : "ar", "short") : "";
  const choices: [boolean, string][] = now
    ? [now.agreed ? [false, "طلب نوقفها"] : [true, "رجع وافق"]]
    : [[true, "وافق"], [false, "مش عايز"]];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
      <span className={now && !now.agreed ? "font-medium text-destructive-ink" : undefined}>
        {t(!now ? "ما اتسألش لو يحب رسايل على واتساب." : now.agreed ? "موافق يوصله رسايل على واتساب." : "مش عايز رسايل على واتساب.")}
      </span>
      {now && (
        // The name is isolated: an Arabic one would otherwise pull an English date apart.
        <span className="text-xs text-muted-foreground">
          {now.by ? tf("كتبها {by} · {when}", { by: `\u2068${now.by}\u2069`, when }) : tf("رد من الموقع · {when}", { when })}
        </span>
      )}
      {save && choices.map(([agreed, label]) => (
        <Button key={label} type="button" variant="link" size="sm" className="h-auto p-0 pointer-coarse:min-h-11" disabled={state === "busy"} onClick={() => void answer(agreed)}>
          {t(label)}
        </Button>
      ))}
      {state === "failed" && <span role="alert" className="basis-full text-xs text-destructive-ink">{t("مقدرناش نحفظ الرد. جرّب تاني.")}</span>}
    </div>
  );
}
