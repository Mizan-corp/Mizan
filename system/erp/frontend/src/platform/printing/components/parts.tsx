import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { dateTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import type { Width } from "../api";

/** One of a few answers, large enough for a kitchen. */
export function Option({ type, name, checked, onChange, children, note }: {
  type: "radio" | "checkbox"; name?: string; checked: boolean; onChange: (on: boolean) => void; children: ReactNode; note?: string;
}) {
  return (
    <label className="flex min-h-14 cursor-pointer items-center gap-3 rounded-xl border border-input bg-card px-4 py-2 font-semibold has-checked:border-primary has-checked:bg-primary/8 has-checked:ring-1 has-checked:ring-primary">
      <input type={type} name={name} className="size-5.5 shrink-0 accent-primary" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span className="min-w-0"><bdi>{children}</bdi>{note && <small className="block text-sm font-normal text-muted-foreground">{note}</small>}</span>
    </label>
  );
}

export function WidthOptions({ width, onChange, name }: { width: Width; onChange: (w: Width) => void; name: string }) {
  const { t } = useErpText();
  return (
    <div role="radiogroup" aria-label={t("عرض الورق")} className="grid grid-cols-2 gap-2">
      {(["80mm", "58mm"] as const).map((w) => (
        <Option key={w} type="radio" name={name} checked={width === w} onChange={() => onChange(w)}><span className="num">{parseInt(w)}</span> {t("مم")}</Option>
      ))}
    </div>
  );
}

/** Something to answer or to know, in the warning's colour. */
export function Tell({ say, more, children }: { say?: string; more?: string; children?: ReactNode }) {
  return (
    <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl bg-warning/15 px-4 py-3.5 text-warning-ink">
      <p className="flex-[1_1_220px]">{say && <strong className="block text-[17px]">{say}</strong>}{more && <span className="block text-sm">{more}</span>}</p>
      {children && <div className="flex gap-2 max-lg:w-full max-lg:*:flex-1">{children}</div>}
    </div>
  );
}

/** What the test paper looks like, to hold the real one against. */
export function Slip({ width, places }: { width: Width; places: string }) {
  const { t } = useErpText();
  return (
    <div className="flex flex-1 flex-col">
      <p className="text-center text-sm text-muted-foreground">{t("الورقة هتطلع كده")}</p>
      <div className={cn("mx-auto my-4 bg-white px-4.5 pt-5.5 pb-8 text-sm leading-relaxed text-black shadow-[0_10px_28px_-14px_rgb(0_0_0/0.35)]", width === "80mm" ? "w-72" : "w-52")}>
        <h3 className="border-t-2 border-black pt-2.5 text-lg font-bold">{t("ورقة تجربة")}</h3>
        <p><bdi>{places}</bdi></p>
        <p>{dateTime(new Date())}</p>
        <p>{t("لو الكلام كله واضح، الطابعة جاهزة.")}</p>
        <p>{t("لو شايف السهمين، العرض مظبوط.")}</p>
        <p className="mt-3 flex justify-between font-bold" aria-hidden="true"><span>{"◄"}</span><span>{"►"}</span></p>
      </div>
    </div>
  );
}
