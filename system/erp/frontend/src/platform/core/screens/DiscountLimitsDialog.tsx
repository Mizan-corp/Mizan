import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { readAmount } from "@/lib/format";
import { Button, ErrorBox, Modal, Spinner } from "@/components/ui";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { useErpText } from "@app/lib/erpStrings";
import "./usersStrings";

interface RoleLimit { code: string; name: string; name_en: string | null; standard: boolean; allowed: boolean; percent: string }

const LIMIT = { min: 0, max: 100 };

/** The most each role that sells may take off a sale, in percent. 0: no discounts. */
export function DiscountLimitsDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { t, tf, named, lang } = useErpText();
  const roles = useQuery({ queryKey: ["discount-limits"], queryFn: () => api.get<RoleLimit[]>("/sales/discount-limits") });
  const [typed, setTyped] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: () => api.put("/sales/discount-limits", { limits: Object.fromEntries(Object.entries(typed).map(([code, v]) => [code, readAmount(v, 2)?.toString() ?? "0"])) }),
    onSuccess: () => {
      onClose();
      qc.invalidateQueries({ queryKey: ["discount-limits"] });
      qc.invalidateQueries({ queryKey: ["discount-limit"] });
    },
  });
  const wrong = (code: string) => amountProblem(typed[code] ?? "", LIMIT);
  const unread = Object.keys(typed).some(wrong);
  return (
    <Modal open onClose={onClose} title={t("أقصى خصم لكل دور")}>
      <form onSubmit={(e) => { e.preventDefault(); if (!save.isPending) save.mutate(); }} className="flex flex-col gap-4">
        <p className="text-sm text-muted-foreground">{t("نسبة من سعر الصنف ومن الفاتورة كلها. صفر يعني بلا خصم.")}</p>
        {roles.isPending ? <Spinner /> : roles.isError ? <ErrorBox message={(roles.error as Error).message} onRetry={() => roles.refetch()} /> : (
          <ul className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto">
            {roles.data.map((r) => {
              const name = named(r.name, r.name_en);
              return (
                <li key={r.code} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-sm">
                  <label htmlFor={`limit-${r.code}`} className="min-w-0 flex-1">
                    <span className="block truncate" lang={lang(name)}>{name}</span>
                    {!r.allowed && <span className="text-xs text-muted-foreground">{t("ليس لهذا الدور صلاحية الخصم")}</span>}
                  </label>
                  <span className="flex shrink-0 items-center gap-1">
                    <AmountInput
                      id={`limit-${r.code}`} quiet {...LIMIT} aria-describedby={wrong(r.code) ? `limit-${r.code}-wrong` : undefined} className="w-20 text-center" disabled={!r.allowed}
                      value={typed[r.code] ?? r.percent} onChange={(v) => setTyped((x) => ({ ...x, [r.code]: v }))}
                      aria-label={tf("أقصى خصم لـ {role} بالمئة", { role: name })}
                    />
                    %
                  </span>
                  {wrong(r.code) && <p id={`limit-${r.code}-wrong`} role="alert" className="basis-full text-xs text-destructive-ink">{tf(wrong(r.code)!, LIMIT)}</p>}
                </li>
              );
            })}
          </ul>
        )}
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <Button type="submit" className="h-10 w-full font-bold" disabled={save.isPending || unread || !Object.keys(typed).length}>
          {save.isPending ? <Spinner /> : t("حفظ")}
        </Button>
      </form>
    </Modal>
  );
}
