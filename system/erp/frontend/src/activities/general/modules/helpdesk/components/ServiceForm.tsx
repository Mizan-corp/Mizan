// One form to add a service or change one: its names, how it is priced and its icon on the website.
import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { readAmount } from "@/lib/format";
import { cn } from "@/lib/utils";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import Choices from "@app/components/Choices";
import { BilingualField } from "@app/framework/BilingualField";
import { currencyLabel, useCurrencyCode } from "@app/lib/currency";
import { useErpText } from "@app/lib/erpStrings";
import { useI18nStore } from "@/i18n";
import { priceWords, SERVICE_ICONS, type PriceKind, type Service, type ServiceValues } from "../service";

const CURRENCIES = ["EGP", "USD", "EUR", "GBP", "SAR", "AED", "QAR"];
const EMPTY: ServiceValues = { name: "", name_en: "", description: "", description_en: "", starting_amount: "", currency: "", price_kind: "starting_at", icon: "" };

function values(s: Service): ServiceValues {
  return { name: s.name, name_en: s.name_en, description: s.description, description_en: s.description_en ?? "", starting_amount: s.starting_amount,
    currency: s.currency, price_kind: s.price_kind, icon: s.icon };
}

export default function ServiceForm({ service, onSaved, onClose, onReload }: {
  /** The service being changed; without one the form adds. */
  service?: Service;
  onSaved: () => void;
  onClose?: () => void;
  /** Read the list again after a save nobody confirmed. */
  onReload: () => Promise<unknown>;
}) {
  const { t, tf } = useErpText();
  const locale = useI18nStore((s) => s.locale);
  const [typedIn, setNow] = useState<ServiceValues>(service ? values(service) : EMPTY);
  // A new service is in the shop's currency; it is asked for only where the shop's isn't known or isn't one a service can have.
  const shops = useCurrencyCode();
  const own = CURRENCIES.find((c) => c === shops);
  const now = typedIn.currency || !own ? typedIn : { ...typedIn, currency: own };
  const asks = !own || (!!service && service.currency !== own);
  const set = (more: Partial<ServiceValues>) => setNow((v) => ({ ...v, ...more }));
  const form = useRef<HTMLFormElement>(null);
  useEffect(() => {
    if (service) form.current?.scrollIntoView?.({ block: "start", behavior: "smooth" });
  }, [service]);
  const quote = now.price_kind === "quote";
  const rule = { positive: now.price_kind !== "fixed" };
  const amount = readAmount(now.starting_amount, 2)?.toFixed(2) ?? "";
  const wrong = !quote && !!amountProblem(now.starting_amount, rule);
  const save = useMutation({
    mutationFn: () => {
      const body = { ...now, starting_amount: quote ? "0" : amount };
      return service ? api.patch(`/helpdesk/offerings/${service.id}`, { expected: values(service), values: body }) : api.post("/helpdesk/offerings", body);
    },
    onSuccess: () => { if (!service) setNow({ ...EMPTY, currency: typedIn.currency }); onSaved(); },
  });
  const typed = quote || (!!amount && !wrong);

  return (
    <form ref={form} aria-label={service ? t("تعديل الخدمة") : t("إضافة خدمة")} className="scroll-mt-4 space-y-4 self-start rounded-2xl border border-border bg-card p-5"
      onSubmit={(e) => { e.preventDefault(); if (!wrong) save.mutate(); }}>
      <h2 className="text-lg font-bold">{service ? t("تعديل الخدمة") : t("إضافة خدمة")}</h2>
      <fieldset disabled={save.isPending || save.isError} className="space-y-4">
        <BilingualField id="svc-name" label={t("اسم الخدمة")} required maxLength={256} value={{ ar: now.name, en: now.name_en }}
          onChange={(v) => set({ name: v.ar, name_en: v.en })} />
        <BilingualField id="svc-description" label={t("وصف الخدمة")} kind="textarea" maxLength={5000} value={{ ar: now.description, en: now.description_en }}
          onChange={(v) => set({ description: v.ar, description_en: v.en })} />
        <div className="space-y-1.5">
          <span id="svc-price-kind" className="block text-xs font-semibold">{t("السعر")}</span>
          <Choices<PriceKind> labelledBy="svc-price-kind" picked={now.price_kind} onPick={(id) => id && set({ price_kind: id })}
            options={[{ id: "starting_at", name: t("يبدأ من") }, { id: "fixed", name: t("سعر ثابت") }, { id: "quote", name: t("حسب الحالة") }]} />
          <div className={cn("grid gap-2 pt-1", asks && !quote && "grid-cols-2")}>
            {!quote && <div className="space-y-1">
              <label htmlFor="svc-amount" className="block text-xs font-semibold">{asks ? t("المبلغ") : tf("المبلغ ({currency})", { currency: currencyLabel(now.currency, locale === "en") })}</label>
              <AmountInput id="svc-amount" required {...rule} value={now.starting_amount}
                onChange={(starting_amount) => set({ starting_amount })} className="pointer-coarse:h-11" />
            </div>}
            {asks && <div className="space-y-1">
              <label htmlFor="svc-currency" className="block text-xs font-semibold">{t("العملة")}</label>
              <Select id="svc-currency" required value={now.currency} onChange={(e) => set({ currency: e.target.value })} className="pointer-coarse:h-11">
                <option value="">{t("اختر العملة")}</option>
                {CURRENCIES.map((c) => <option key={c} value={c}>{c}</option>)}
              </Select>
            </div>}
          </div>
          {typed && now.currency && <p className="text-xs text-muted-foreground">{tf("يقرأه الزائر: {price}", { price: priceWords({ ...now, starting_amount: amount }, { t, tf }, locale) })}</p>}
        </div>
        <div className="space-y-1.5">
          <span id="svc-icon" className="block text-xs font-semibold">{t("أيقونة الخدمة في الموقع (اختيارية)")}</span>
          <div role="group" aria-labelledby="svc-icon" className="grid grid-cols-[repeat(auto-fill,minmax(2.75rem,1fr))] gap-1">
            {Object.entries(SERVICE_ICONS).map(([id, { icon: Icon, name }]) => (
              <button key={id} type="button" aria-label={t(name)} title={t(name)} aria-pressed={now.icon === id} onClick={() => set({ icon: now.icon === id ? "" : id })}
                className={cn("flex h-11 items-center justify-center rounded-md border border-transparent text-muted-foreground hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/40",
                  now.icon === id && "border-primary text-primary")}>
                <Icon className="size-5" aria-hidden />
              </button>
            ))}
          </div>
        </div>
        <Button type="submit" className="w-full pointer-coarse:h-11">{save.isPending ? t("جارٍ الحفظ...") : service ? t("حفظ التعديل") : t("إضافة الخدمة")}</Button>
      </fieldset>
      {save.isError && (
        <div role="alert" className="space-y-2 text-sm">
          <p>{service ? t("لم يتأكد حفظ التعديل، أو تغيّرت الخدمة منذ فتحتها. حدّث القائمة ثم افتحها من جديد.")
            : t("لم يتأكد الحفظ. راجع القائمة قبل الإرسال مرة أخرى حتى لا تتكرر الخدمة.")}</p>
          <Button type="button" variant="outline" className="pointer-coarse:h-11" onClick={async () => { await onReload(); save.reset(); onClose?.(); }}>{t("تحديث القائمة")}</Button>
        </div>
      )}
      {onClose && !save.isError && <Button type="button" variant="ghost" className="w-full pointer-coarse:h-11" disabled={save.isPending} onClick={onClose}>{t("إلغاء")}</Button>}
    </form>
  );
}
