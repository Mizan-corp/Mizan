import { fontFaces } from "@/lib/theme";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { moneyIn, useCurrency } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { contrast } from "@app/platform/core/components/signin/looks";
import { useColoursOnPage, useThemes } from "../data";
import "./strings";

const INK = "#262321", PLEX = `"IBM Plex Sans Arabic", sans-serif`;

/** A page of the work in the colours and the font on the page, saved or not. */
export default function SystemPreview({ values }: SettingsViewProps) {
  const { t, en } = useErpText({ "الكاشير": "Till", "فاتورة جديدة": "New invoice" });
  const currency = useCurrency();
  const { primary, background, sidebar, accent, card } = useColoursOnPage(values);
  const files = useThemes().data?.fonts ?? [];
  const font = String(values["themes.font"] ?? ""), house = font === "mizan";
  const dark = contrast(sidebar, "#FFFFFF") >= 4.5;
  const name = String((en && values["settings.name_en"]) || values["settings.name"] || t("ميزان"));
  return (
    <div aria-hidden className="grid min-h-58 grid-cols-[6.5rem_minmax(0,1fr)] overflow-hidden rounded-lg text-[13px] leading-relaxed shadow-sm ring-1 ring-border"
      style={{ background, color: INK, fontFamily: house ? `"Manrope", ${PLEX}` : font ? `"${font}", ${PLEX}` : undefined }}>
      <style>{fontFaces(files.filter((f) => f.family === (house ? "Manrope" : font))).join("\n")}</style>
      <div className="grid content-start gap-1 px-2 py-3" style={{ background: sidebar, color: dark ? "#FFFFFF" : INK }}>
        <b className="line-clamp-2 px-2 pb-1.5" dir="auto">{name}</b>
        {["الكاشير", "الفواتير", "المخزون", "العملاء"].map((x, i) => (
          <span key={x} className="rounded-md px-2 py-0.5" style={i ? undefined : { background: dark ? "rgb(255 255 255 / .16)" : accent }}>{t(x)}</span>
        ))}
      </div>
      <div className="grid content-start gap-2 p-3.5">
        <b>{t("الفواتير")}</b>
        {[["INV-1042", 395], ["INV-1041", 1250]].map(([no, amount]) => (
          <p key={no} className="flex justify-between gap-3 rounded-lg px-2.5 py-1.5" style={{ background: card }}><bdi>{no}</bdi><span>{moneyIn(Number(amount), currency)}</span></p>
        ))}
        <span className="rounded-md py-1.5 text-center font-medium" style={{ background: primary, color: contrast(primary, "#FFFFFF") >= 4.5 ? "#FFFFFF" : INK }}>{t("فاتورة جديدة")}</span>
      </div>
    </div>
  );
}
