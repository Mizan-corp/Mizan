// /website while the shop has no website yet: what it is, and the one button that switches it on.
// Switching on publishes nothing; the owner builds the site and publishes it from there. A site published before was closed
// to its visitors by switching this off, and opens again.
import { useState } from "react";
import { Globe } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { PageHeader } from "@/components/app/shared";
import { Button, ErrorBox, Spinner } from "@/components/ui";
import { useTranslation } from "@/i18n";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";

export default function WebsiteOff() {
  const { locale } = useTranslation();
  const L = (ar: string, en: string) => (locale === "en" ? en : ar);
  const mayTurnOn = useAuth((s) => s.can)("settings");
  const toggleModule = useModulesStore((s) => s.toggleModule);
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function turnOn() {
    setBusy(true);
    setError(null);
    try {
      await toggleModule("website", true); // the route shows the website itself from here on
      void qc.invalidateQueries({ queryKey: ["role-screens"] });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : L("مقدرناش نشغّل الموقع. جرّب تاني.", "We couldn't turn the website on. Try again."));
      setBusy(false);
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={L("الموقع", "Website")} />
      <section className="grid place-items-center gap-4 rounded-2xl border border-border bg-card px-5 py-12 text-center sm:py-16">
        <span className="grid size-14 place-items-center rounded-2xl bg-accent text-accent-foreground">
          <Globe aria-hidden="true" className="size-7" />
        </span>
        <div className="max-w-md space-y-2">
          <h2 className="text-lg font-bold text-foreground">{L("موقع لمحلك على الإنترنت", "A website for your shop")}</h2>
          <p className="text-sm leading-relaxed text-muted-foreground">
            {L("الزباين يشوفوا أصنافك ويطلبوا منها، والطلبات توصلك هنا.", "Customers see your products and order them, and the orders reach you here.")}
          </p>
          <p className="text-sm leading-relaxed text-muted-foreground">
            {L("محدش هيشوف حاجة غير لما تجهّز الموقع وتنشره بنفسك. ولو كان منشور قبل كده، هيرجع زي ما كان.",
              "Nobody sees anything until you set the site up and publish it yourself. A site you published before comes back as it was.")}
          </p>
        </div>
        {error && <ErrorBox message={error} />}
        {mayTurnOn ? (
          <Button size="lg" onClick={turnOn} disabled={busy}>
            {busy && <Spinner className="size-4" />}
            {L("شغّل الموقع", "Turn on the website")}
          </Button>
        ) : (
          <p className="text-sm font-medium text-foreground">{L("اطلب من صاحب المحل يشغّله.", "Ask the shop's owner to turn it on.")}</p>
        )}
      </section>
    </div>
  );
}
