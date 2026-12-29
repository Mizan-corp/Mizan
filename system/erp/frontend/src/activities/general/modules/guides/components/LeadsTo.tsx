// What the guide leads to, at its end: one service or product, as the shop has it today.
import { TriangleAlert } from "lucide-react";
import { Button } from "@/components/kit/button";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import "../guidesStrings";
import type { GuideRecord, Site } from "../api";
import { dirOf } from "../lib";
import { Panel, Wrong } from "./Panel";
import { RecordPicture } from "./RecordPicker";

export default function LeadsTo({ record, site, wrong, onChoose }: { record: GuideRecord | null; site: Site; wrong: boolean; onChoose: () => void }) {
  const { t, en, named, lang } = useErpText();
  const service = record?.kind === "service", kind = t(service ? "خدمة" : "منتج");
  const name = record ? named(record.name, record.name_en) : "", price = record && (en ? record.price_en : record.price);
  const canChoose = site.sources.length > 0, can = useAuth((s) => s.can);
  // A product always leads to its own page; a service needs a way to be asked for.
  const noButton = !site.services_have_button && (record ? service && record.on_site : site.sources.some((s) => s.kind === "service")) && (
    <>
      {t("موقعك مفيهوش نموذج طلب ولا واتساب ولا تليفون، فالخدمة هتظهر من غير زرار.")}{" "}
      {can("settings") && <TenantLink to="/settings/shop?at=settings.whatsapp" className="inline-flex items-center font-medium text-primary underline underline-offset-4 pointer-coarse:-my-3 pointer-coarse:min-h-11">{t("ضيف رقمك")}</TenantLink>}
    </>
  );
  return (
    <Panel>
      <div className="px-4 pt-4 pb-4.5 sm:px-5">
        <h2 className="mb-2.5 font-semibold">{t("في آخر الدليل")}</h2>
        {record && !record.on_site && (
          <p className="mb-2.5 flex items-start gap-2 rounded-lg bg-warning/15 px-3 py-2.5 text-[13px] leading-relaxed text-warning-ink">
            <TriangleAlert className="mt-0.75 size-4 shrink-0" aria-hidden />
            {t(service ? "الخدمة دي مش على الموقع دلوقتي، فالدليل باين من غيرها. اعرضها تاني من صفحتها أو اختار غيرها."
              : "المنتج ده مش على الموقع دلوقتي، فالدليل باين من غيره. اعرضه تاني من صفحته أو اختار غيره.")}
          </p>
        )}
        <div className={cn("flex items-center gap-x-3.5 gap-y-2 rounded-lg border p-2.5 max-sm:flex-wrap", !record && "border-dashed border-input px-3.5 py-3", wrong && "border-solid border-destructive ring-3 ring-destructive/20")}>
          {record ? (
            <>
              <RecordPicture record={record} className="size-14" />
              <span className="min-w-0 flex-1 max-sm:basis-1/2">
                <span className="block font-medium break-words"><bdi lang={lang(name)} dir={dirOf(name || kind)}>{name || kind}</bdi></span>
                <span className="block text-[13px] text-muted-foreground">{[name && kind, price].filter(Boolean).join(" · ")}</span>
              </span>
            </>
          ) : <p className="min-w-0 flex-1 text-[13px] leading-relaxed text-muted-foreground max-sm:basis-full">{noButton || t("بيظهر بسعره وزرار الطلب، والزبون بيوصله من الدليل على طول.")}</p>}
          {canChoose && <Button id="g-record" type="button" variant="outline" className={cn("h-9 px-3", record && "max-sm:ms-17.5")} aria-describedby={wrong ? "g-record-wrong" : undefined} onClick={onChoose}>
            {record ? t("غيّره") : t("اختار خدمة أو منتج")}
          </Button>}
        </div>
        {record && noButton && <p className="mt-2.5 text-[13px] leading-relaxed text-muted-foreground">{noButton}</p>}
        {wrong && <Wrong id="g-record-wrong">{t("الدليل محتاج خدمة أو منتج في آخره عشان يتنشر.")}</Wrong>}
      </div>
    </Panel>
  );
}
