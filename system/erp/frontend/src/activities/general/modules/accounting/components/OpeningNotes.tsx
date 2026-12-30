// What the opening entry doesn't have: cash that left a drawer at a closing and is written in no safe, and what Mizan holds no figure for.
import { Link } from "react-router-dom";
import { ChevronDown } from "lucide-react";
import { date, moneyEGP } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import type { TakenOut } from "../api";
import { PERM } from "./shared";

const LINK = "font-semibold text-primary underline-offset-4 hover:underline";
const SUMMARY = "flex min-h-8 w-fit cursor-pointer list-none items-center gap-1 pointer-coarse:min-h-11";

const NOT_COUNTED = [
  "الضرايب المستحقة", "فلوس الدفع عند الاستلام اللي لسه مع المندوب", "القروض", "الفواتير اللي لسه ماتدفعتش، زي الإيجار والكهربا", "الأجهزة والأثاث والعربيات", "رأس المال",
];

/** Asked, not counted: whoever closed the shift knows where the money is. */
export function TakenOutOfDrawers({ out }: { out: TakenOut }) {
  const { t, tf, lang } = useErpText();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  return (
    <section className="flex flex-col gap-2 rounded-xl border border-line bg-card p-4 text-sm" aria-labelledby="taken-out">
      <h2 id="taken-out" className="font-bold">{tf("{amount} خرجت من الأدراج عند قفل الورديات. هي فين دلوقتي؟", { amount: moneyEGP(out.total) })}</h2>
      <p className="text-muted">{t("مش مكتوبة في أي خزنة، فالقيد مش حاسبها. لو لسه في الدرج، افتح الوردية الجاية بيها، ولو في خزنة، سجّلها إيداع فيها، وبعدين حدّث المعاينة. لو صاحب المحل أخدها أو اتصرفت، سيبها، مش هتتحسب.")}</p>
      {can("finance") && <Link to={tenantTo("/finance")} className={`${LINK} flex w-fit items-center pointer-coarse:min-h-11`}>{t("افتح الخزن")}</Link>}
      <details className="group">
        <summary className={`${SUMMARY} text-xs font-semibold text-muted`}>
          {tf("القفلات دي ({n})", { n: out.count })} <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <ul className="divide-y divide-line/60">
          {out.rows.map((r) => (
            <li key={r.shift_id} className="flex items-start justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="wrap-anywhere"><bdi lang={lang(r.branch)}>{r.branch}</bdi> · {date(r.closed_at)}</p>
                {r.who && <p className="text-xs text-muted wrap-anywhere">{r.received ? tf("استلمها {name}", { name: r.who }) : tf("قفل الوردية {name}", { name: r.who })}</p>}
              </div>
              <span className="num shrink-0 font-semibold">{moneyEGP(r.amount)}</span>
            </li>
          ))}
        </ul>
        <p className="pt-2 text-xs text-muted">
          {out.count > out.rows.length && <>{tf("آخر {n} قفلة. الباقي أقدم.", { n: out.rows.length })} </>}{t("اللي يتسجّل إيداع بيفضل في القايمة دي، وهي مابتمنعش الترحيل.")}
        </p>
      </details>
    </section>
  );
}

export function NotCounted() {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const can = useAuth((s) => s.can);
  return (
    <details className="group text-sm text-muted">
      <summary className={SUMMARY}>
        {t("القيد ده مابيحسبش كل حاجة. شوف إيه اللي مش فيه")} <ChevronDown className="size-3.5 shrink-0 transition-transform group-open:rotate-180" aria-hidden />
      </summary>
      <ul className="list-inside list-disc py-2 leading-7">{NOT_COUNTED.map((x) => <li key={x}>{t(x)}</li>)}</ul>
      {can(PERM.journal) ? <Link to={tenantTo("/accounting/journal")} className={`${LINK} flex w-fit items-center pointer-coarse:min-h-11`}>{t("سجّلها بقيد يدوي")}</Link> : <p>{t("سجّلها بقيد يدوي")}</p>}
    </details>
  );
}
