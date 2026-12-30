import { useState } from "react";
import { useHref } from "react-router-dom";
import { Button } from "@/components/kit/button";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { signInAddress } from "@app/lib/tenant";
import "./settingsStrings";

/** Where the shop's people sign in, to send to someone new. */
export default function SignInLink() {
  const { t } = useErpText();
  const slug = useAuth((s) => s.tenant?.slug);
  const address = window.location.origin + useHref(signInAddress(slug));
  const [said, setSaid] = useState("");
  const copy = () => navigator.clipboard.writeText(address).then(() => setSaid(t("اتنسخ")), () => setSaid(t("مانسخش. علّم على اللينك وانسخه.")));
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
      <a href={address} target="_blank" rel="noreferrer" dir="ltr" className="min-w-0 break-all py-2 text-primary underline underline-offset-4">{address.replace(/^https?:\/\//, "")}</a>
      <Button variant="outline" data-control className="h-11 bg-card md:h-10" onClick={() => void copy()}>{t("انسخه")}</Button>
      <span role="status" className="text-[13px] text-muted-foreground">{said}</span>
    </div>
  );
}
