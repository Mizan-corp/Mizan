import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ArrowUpLeft, Check, ChevronDown, ChevronRight, CreditCard, FlaskConical, MessageCircle, ShieldCheck, Smartphone } from "lucide-react";
import {
  actions,
  type Invoice,
  type Owner,
  type PaymentMethod,
  type Plan,
  useAction,
  useActivityChange,
  useActivityPreview,
  useDeveloperActivities,
  useCheckoutQuote,
  useMe,
  usePlans,
  useStorage,
  useWorkspace,
  useWorkspaces,
  type Workspace as WorkspaceT,
} from "@app/lib/data";
import { useOpenWorkspace } from "@app/lib/open";
import { ago, date, errorText, LICENCE_STATUS, MODE, money, num, offeredSectors, paidState, planLabel, sectorLabel, trialState } from "@app/lib/format";
import { cn } from "@/lib/utils";
import { toast } from "sonner";
import { PHONE_DIGITS, whatsappHref } from "@/lib/contact";
import { SETUP } from "@/lib/plans";
import { planSpans } from "@/lib/planTime";
import { appUrl, workspaceUrl } from "@/lib/urls";
import { Badge, Button, buttonClass, ErrorNote, Field, Input, LoadError, Meter, Modal, ModalActions, PageSkeleton, Panel, Money, Select } from "@app/ui";
import { DownloadButton } from "@app/DownloadDialog";
import { InvoiceTable } from "@app/pages/Invoices";

const SUMMARY = "flex w-fit cursor-pointer list-none items-center gap-1 text-[13px] font-semibold text-wine hover:underline pointer-coarse:min-h-11 [&::-webkit-details-marker]:hidden";

const ORDER = ["trial", "starter", "pro", "enterprise"];

/** First on the page: until when it's paid, then what he came to do (`children`). */
function CurrentPlan({ w, invoices, children }: { w: WorkspaceT; invoices: Invoice[]; children: ReactNode }) {
  const trial = w.plan === "trial" ? trialState(w.trial_days_left) : null;
  const p = trial ? null : paidState(w.paid_days_left);
  const [now, ...later] = trial || p?.ended ? [] : planSpans(invoices);
  const end = now?.until ?? w.paid_until;
  const tone = (trial ?? p)?.tone;
  const plan = `باقة ${planLabel(w.plan)}`;

  let title = plan;
  let note: string | undefined;
  if (trial) {
    title = trial.text;
    note = (w.trial_days_left ?? 1) <= 0
      ? "بياناتك محفوظة، لكن لا يمكن إضافة مبيعات جديدة حتى تشترك."
      : "كل الميزات متاحة أثناء التجربة. اشترك قبل انتهائها لتستمر بدون توقف.";
  } else if (p?.ended) {
    title = `انتهى الاشتراك في ${date(end)}`;
    note = "مساحة العمل للقراءة فقط وبياناتك محفوظة. جدّد لتعود الإضافة والتعديل فورًا.";
  } else if (end) {
    title = `${now?.free ? "مجانًا" : "مدفوع"} حتى ${date(end)}`;
    if (now?.free) note = later.length ? undefined : "هذه الفترة بدون مقابل. لتستمر بعدها، اشترك قبل نهايتها.";
    else if (p) note = "جدّد قبل نهاية الفترة لتستمر بدون توقف؛ تبدأ الفترة الجديدة من نهاية الحالية.";
  }

  return (
    <Panel>
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-5">
        <div className="min-w-0">
          <h2 className={cn("title text-2xl text-balance", tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : "text-ink")}>{title}</h2>
          <p className="mt-1 text-sm text-ink-2">
            {trial ? w.trial_ends_at && `${(w.trial_days_left ?? 1) <= 0 ? "انتهت في" : "تنتهي في"} ${date(w.trial_ends_at)}` : (
              <>
                {end && `${plan} · `}
                {now?.free ? "بدون مقابل" : w.monthly_price_egp == null ? "السعر بالاتفاق" : <><Money value={w.monthly_price_egp} /> شهريًا</>}
                {p && !p.ended && ` · ${p.text}`}
              </>
            )}
          </p>
          {later.map((s) => (
            <p key={s.until} className="mt-1 text-sm text-ink-2">
              ثم باقة {planLabel(s.plan)}، {s.free ? "مجانًا" : "مدفوعة"} حتى {date(s.until)}
            </p>
          ))}
          {note && <p className="mt-3 text-sm leading-relaxed text-ink-2">{note}</p>}
        </div>
        <div className="flex w-full flex-wrap gap-2 max-sm:[&>*]:w-full sm:w-auto">{children}</div>
      </div>
    </Panel>
  );
}

/** While there is no online payment: how a shop pays, step by step. The methods are the ones the team records. */
function HowToPay({ me }: { me: Owner }) {
  const steps = [
    { title: "اختر الباقة", body: <>زر كل باقة يفتح واتساب برسالة جاهزة لنا. أو اتصل بنا: <a href={`tel:+${PHONE_DIGITS}`} dir="ltr" className="data inline-block font-semibold text-wine hover:underline">0{PHONE_DIGITS.slice(2)}</a></> },
    { title: "ادفع بالطريقة المتفق عليها", body: "إنستاباي، أو محفظة إلكترونية، أو تحويل بنكي، أو نقدًا. الدفع عبر الإنترنت غير متاح بعد." },
    { title: "نؤكد وصول المبلغ", body: `تتفعّل باقتك وتظهر الفاتورة هنا، ${me.email_verified ? "ويصلك الإيصال على بريدك." : "ومعها إيصالها للتنزيل."}` },
  ];
  return (
    <Panel title="كيف تدفع" className="mb-4">
      <ol className="grid gap-3 text-sm leading-relaxed text-ink-2 sm:grid-cols-3 sm:gap-5">
        {steps.map((s, i) => (
          <li key={s.title} className="flex gap-3">
            <span className="data flex size-6 shrink-0 items-center justify-center rounded-full bg-wine-soft text-xs font-bold text-wine">{i + 1}</span>
            <span>
              <b className="block text-ink">{s.title}</b>
              {s.body}
            </span>
          </li>
        ))}
      </ol>
    </Panel>
  );
}

/** When the paid plan runs, in words: the owner reads this before paying (#68). */
function QuoteNote({ id, plan, cycle }: { id: string; plan: string; cycle: "monthly" | "annual" }) {
  const q = useCheckoutQuote(id, plan, cycle);
  if (q.isPending) return <p className="mt-2 text-[13px] text-mute">نحسب موعد بدء الاشتراك…</p>;
  if (q.isError || !q.data) return <ErrorNote>{errorText(q.error)}</ErrorNote>;
  const d = q.data;
  const target = planLabel(d.plan);
  const current = planLabel(d.current_plan);
  let text: string;
  if (d.kind === "upgrade") {
    text = `تنتقل إلى باقة ${target} فور الدفع، وتستمر حتى ${date(d.period_end)}.`;
    if (d.credit_days > 0) {
      text += ` يشمل ذلك ${d.credit_days} يومًا إضافيًا مقابل ما تبقى من فترتك المدفوعة في باقة ${current} (${money(d.credit_egp)}).`;
    }
  } else if (d.kind === "downgrade") {
    text = `تبقى على باقة ${current} حتى ${date(d.period_start)}، ثم تبدأ باقة ${target} وتستمر حتى ${date(d.period_end)}.`;
  } else if (d.kind === "renewal") {
    text = `تبدأ الفترة الجديدة عند انتهاء الحالية: من ${date(d.period_start)} إلى ${date(d.period_end)}.`;
  } else {
    text = `يبدأ الاشتراك فور الدفع ويستمر حتى ${date(d.period_end)}.`;
  }
  return <p className="mt-2 text-[13px] leading-relaxed text-ink-2">{text}</p>;
}

function PayDialog({
  open,
  onClose,
  plan,
  cycle,
  workspace,
  me,
  methods,
  testMode,
}: {
  open: boolean;
  onClose: () => void;
  plan: Plan;
  cycle: "monthly" | "annual";
  workspace: WorkspaceT;
  me: Owner;
  methods: PaymentMethod[];
  testMode: boolean;
}) {
  const [phone, setPhone] = useState(me.phone ?? "");
  const [email, setEmail] = useState(me.email ?? "");
  const choices = methods.filter((m): m is "card" | "wallet" => m === "card" || m === "wallet");
  const [method, setMethod] = useState<"card" | "wallet" | undefined>(choices[0]);
  const [wallet, setWallet] = useState(me.phone ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const amount = cycle === "annual" ? plan.price_annual_egp : plan.price_monthly_egp;
  const quote = useCheckoutQuote(workspace.id, plan.id, cycle);
  const walletOk = /^(?:\+?20|0020)?0?1[0125]\d{8}$/.test(wallet.replace(/[\s-]/g, ""));
  const ready = phone.trim().length >= 6 && (method !== "wallet" || walletOk);

  async function pay() {
    setBusy(true);
    setError(null);
    try {
      if (phone.trim() !== (me.phone ?? "") || email.trim() !== (me.email ?? "")) {
        await actions.updateMe({ phone: phone.trim(), email: email.trim() });
      }
      const r = await actions.checkout({
        id: workspace.id,
        plan: plan.id,
        cycle,
        method,
        wallet_number: method === "wallet" ? wallet.trim() : undefined,
      });
      window.location.assign(r.checkout_url);
    } catch (e) {
      setError(errorText(e));
      setBusy(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={`باقة ${planLabel(plan.id)} · ${workspace.name}`}
      description={
        method === "wallet"
          ? "ستنتقل إلى صفحة Paymob لتأكيد الدفع من محفظتك. يتفعّل الاشتراك فور نجاح الدفع."
          : "ستنتقل إلى صفحة الدفع الآمنة من Paymob. يتفعّل الاشتراك فور نجاح الدفع."
      }
    >
      {testMode && (
        <div className="mb-3 flex items-start gap-2 rounded-lg bg-warn/12 px-3.5 py-2.5 text-[13px] text-ink-2">
          <FlaskConical className="mt-0.5 size-4 shrink-0 text-warn" />
          <span>وضع التجربة: الدفع عبر Paymob التجريبي، ولا يُخصم أي مال حقيقي.</span>
        </div>
      )}
      <div className="flex items-baseline justify-between rounded-lg bg-sand/60 px-4 py-3">
        <span className="text-sm text-ink-2">{cycle === "annual" ? "اشتراك سنوي" : "اشتراك شهري"}</span>
        <Money value={amount} className="text-xl font-bold text-ink" />
      </div>
      <QuoteNote id={workspace.id} plan={plan.id} cycle={cycle} />
      {choices.length > 0 && (
        <fieldset className="mt-4">
          <legend className="mb-2 text-sm font-semibold text-ink">طريقة الدفع</legend>
          <div className="grid grid-cols-2 gap-2" role="radiogroup">
            {(["card", "wallet"] as const).map((m) => {
              const available = choices.includes(m);
              const selected = method === m;
              const Icon = m === "card" ? CreditCard : Smartphone;
              return (
                <button
                  key={m}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  disabled={!available}
                  onClick={() => setMethod(m)}
                  className={cn(
                    "flex items-start gap-2.5 rounded-lg border p-3 text-start transition-colors focus-visible:outline-2 focus-visible:outline-wine disabled:cursor-not-allowed disabled:opacity-55",
                    selected ? "border-wine bg-wine-soft" : "border-line bg-card hover:border-ink-2/30",
                  )}
                >
                  <Icon className={cn("mt-0.5 size-5 shrink-0", selected ? "text-wine" : "text-mute")} />
                  <span>
                    <span className="block text-sm font-semibold text-ink">{m === "card" ? "بطاقة بنكية" : "محفظة إلكترونية"}</span>
                    <span className="block text-[12px] leading-snug text-mute">
                      {!available
                        ? "قريبًا"
                        : m === "card"
                          ? "فيزا، ماستركارد، ميزة"
                          : "فودافون كاش، أورنچ، اتصالات، وي"}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>
        </fieldset>
      )}
      <div className="mt-4 grid gap-4">
        {method === "wallet" && (
          <Field
            label="رقم المحفظة"
            hint={walletOk || !wallet ? "الرقم المسجل عليه المحفظة. ستؤكد الدفع برمز من محفظتك." : "11 رقمًا يبدأ بـ 010 أو 011 أو 012 أو 015."}
          >
            <Input
              value={wallet}
              onChange={(e) => setWallet(e.target.value)}
              inputMode="tel"
              dir="ltr"
              className="text-start"
              placeholder="01xxxxxxxxx"
              aria-invalid={!!wallet && !walletOk}
            />
          </Field>
        )}
        <Field label="رقم الموبايل" hint="لإيصال الدفع.">
          <Input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" dir="ltr" className="text-start" placeholder="01xxxxxxxxx" required />
        </Field>
        <Field label="البريد الإلكتروني" hint="يصلك عليه إيصال الدفع.">
          <Input value={email} onChange={(e) => setEmail(e.target.value)} type="email" dir="ltr" className="text-start" placeholder="name@example.com" />
        </Field>
      </div>
      <p className="mt-4 text-[12px] leading-relaxed text-mute">
        بالدفع توافق على{" "}
        <a href={appUrl("website", "/terms")} target="_blank" rel="noopener noreferrer" className="font-semibold text-wine hover:underline">
          شروط الاستخدام
        </a>{" "}
        و
        <a href={appUrl("website", "/refund-policy")} target="_blank" rel="noopener noreferrer" className="font-semibold text-wine hover:underline">
          سياسة الاسترداد
        </a>
        . لا يتجدد الاشتراك تلقائيًا، ويمكن استرداد أول دفعة خلال 14 يومًا.
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      <ModalActions>
        <Button variant="primary" busy={busy} onClick={pay} disabled={!ready || quote.isPending}>
          {method === "wallet" ? <Smartphone /> : <CreditCard />} ادفع {money(amount)}
        </Button>
        <Button variant="ghost" onClick={onClose}>
          إلغاء
        </Button>
      </ModalActions>
    </Modal>
  );
}

const workspaceLine = (w: Pick<WorkspaceT, "name" | "slug">) => `مساحة العمل: ${w.name}${w.slug ? ` (${w.slug})` : ""}.`;

/** The WhatsApp message that asks for a plan: which one, for how long, for which workspace. */
export function planMessage(w: Pick<WorkspaceT, "name" | "slug">, p: Plan, cycle: "monthly" | "annual"): string {
  const price = cycle === "annual" ? p.price_annual_egp : p.price_monthly_egp;
  const what = price == null ? "" : cycle === "annual" ? `، سنة بـ ${money(price)}` : `، شهر بـ ${money(price)}`;
  return `أريد باقة ${planLabel(p.id)} من ميزان${what}. ${workspaceLine(w)}`;
}

export function Plans({ w, me }: { w: WorkspaceT; me: Owner }) {
  const q = usePlans();
  const [params] = useSearchParams();
  const [cycle, setCycle] = useState<"monthly" | "annual">(params.get("cycle") === "annual" ? "annual" : "monthly");
  const [paying, setPaying] = useState<Plan | null>(null);
  const wanted = params.get("plan");
  const ref = useRef<HTMLElement>(null);

  useEffect(() => {
    if (wanted && q.data) ref.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [wanted, q.data]);

  if (!q.data) return null;
  const current = ORDER.indexOf(w.plan);

  return (
    <section ref={ref} id="plans" className="scroll-mt-24">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="title text-xl text-ink">{w.plan === "trial" ? "اختر باقتك" : paidState(w.paid_days_left) ? "جدّد اشتراكك أو غيّر باقتك" : "الباقات"}</h2>
          <p className="mt-1 text-sm text-mute">
            الأسعار بالجنيه المصري. السنوي بسعر {q.data.annual_months_charged} أشهر. {q.data.all_activities}.
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-line bg-card p-1" role="radiogroup" aria-label="مدة الاشتراك">
          {(["monthly", "annual"] as const).map((c) => (
            <button
              key={c}
              role="radio"
              aria-checked={cycle === c}
              onClick={() => setCycle(c)}
              className={cn("h-8 rounded-md px-4 text-sm font-semibold transition-colors", cycle === c ? "bg-wine text-white" : "text-ink-2 hover:bg-sand")}
            >
              {c === "monthly" ? "شهري" : "سنوي"}
            </button>
          ))}
        </div>
      </div>

      {!q.data.online_payment && (
        <HowToPay me={me} />
      )}

      <div className="grid gap-4 lg:grid-cols-3">
        {q.data.plans.map((p) => {
          const rank = ORDER.indexOf(p.id);
          const isCurrent = p.id === w.plan;
          const highlight = wanted ? wanted === p.id : p.popular;
          const price = cycle === "annual" ? p.price_annual_egp : p.price_monthly_egp;
          const label = price == null ? "اسألنا عن السعر" : isCurrent ? "جدّد الاشتراك" : rank > current ? (w.plan === "trial" ? "اشترك" : "رقِّ إلى هذه الباقة") : "انتقل إلى هذه الباقة";
          return (
            <article
              key={p.id}
              // One under the other on a phone: his own plan, the one he renews, is on top.
              className={cn("flex flex-col rounded-2xl border bg-card p-5 shadow-xs", highlight ? "border-wine ring-1 ring-wine" : "border-line", isCurrent && "max-lg:order-first")}
            >
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-lg font-bold text-ink">{planLabel(p.id)}</h3>
                {isCurrent ? (
                  <span className="rounded-md bg-wine-soft px-2 py-0.5 text-xs font-semibold text-wine">باقتك الحالية</span>
                ) : (
                  p.popular && <span className="rounded-md bg-sand px-2 py-0.5 text-xs font-semibold text-ink-2">نرشّحها</span>
                )}
              </div>
              <div className="mt-3 flex items-baseline gap-1">
                {price == null ? (
                  <span className="text-3xl font-bold text-ink">بالاتفاق</span>
                ) : (
                  <>
                    <Money value={price} className="text-3xl font-bold text-ink" />
                    <span className="text-sm text-mute">/ {cycle === "annual" ? "سنة" : "شهر"}</span>
                  </>
                )}
              </div>
              <ul className="mt-4 grid flex-1 content-start gap-2 text-sm text-ink-2">
                {p.features.map((f) => (
                  <li key={f} className="flex items-start gap-2">
                    <Check className="mt-0.5 size-4 shrink-0 text-ok" /> {f}
                  </li>
                ))}
              </ul>
              {price != null && q.data.online_payment ? (
                <Button
                  variant={highlight ? "primary" : "secondary"}
                  className="mt-5 w-full"
                  disabled={w.status === "suspended"}
                  onClick={() => setPaying(p)}
                >
                  {label}
                </Button>
              ) : (
                // No checkout (Enterprise, or no online payment yet): WhatsApp, with the plan and workspace written out.
                <a
                  href={whatsappHref(planMessage(w, p, cycle))}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={cn("mt-5 w-full", buttonClass(highlight ? "primary" : "secondary"))}
                >
                  <MessageCircle /> {label}
                </a>
              )}
            </article>
          );
        })}
      </div>
      <p className="mt-3 text-[13px] text-mute">
        {SETUP.price.ar}{SETUP.offer && ` ${SETUP.offer.ar}`}
      </p>
      {q.data.online_payment && (
        <p className="mt-1.5 flex items-center gap-1.5 text-[13px] text-mute">
          <ShieldCheck className="size-4" /> الدفع ببطاقات فيزا وماستركارد وميزة والمحافظ عبر Paymob. لا نحتفظ ببيانات بطاقتك.
        </p>
      )}
      {paying && (
        <PayDialog
          open
          onClose={() => setPaying(null)}
          plan={paying}
          cycle={cycle}
          workspace={w}
          me={me}
          methods={q.data.payment_methods ?? []}
          testMode={!!q.data.test_mode}
        />
      )}
    </section>
  );
}

function size(bytes: number): string {
  if (bytes >= 1024 ** 3) return `${+(bytes / 1024 ** 3).toFixed(1)} جيجابايت`;
  if (bytes >= 1024 ** 2) return `${+(bytes / 1024 ** 2).toFixed(1)} ميجابايت`;
  return `${Math.max(1, Math.round(bytes / 1024))} كيلوبايت`;
}

/** Storage among the plan's limits (ADR-006 D3); what takes the space, by module, is folded under it. */
function Storage({ id }: { id: string }) {
  const [refresh, setRefresh] = useState(false);
  const q = useStorage(id, refresh);
  const s = q.data;
  if (q.isLoading) return <div className="h-10 animate-pulse rounded-lg bg-sand/60" aria-busy="true" />;
  if (q.isError || !s) return <p className="text-sm text-bad">تعذّر حساب مساحة التخزين الآن.</p>;
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between text-sm">
        <span className="text-ink-2">مساحة التخزين</span>
        <span className="data text-ink">{size(s.used_bytes)} <span className="text-mute">/ {size(s.limit_bytes)}</span></span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-sand" role="meter" aria-valuenow={s.percent} aria-valuemax={100} aria-label="مساحة التخزين">
        <div className={cn("h-full rounded-full", s.state === "full" ? "bg-bad" : s.state === "warn" ? "bg-warn" : "bg-mute")}
          style={{ width: `${Math.max(2, Math.min(100, s.percent))}%` }} />
      </div>
      {s.state !== "ok" && (
        <p className={cn("mt-2 text-sm", s.state === "full" ? "text-bad" : "text-warn")}>
          {s.state === "full"
            ? "المساحة ممتلئة: رفع الملفات متوقف، والبيع والعمل اليومي مستمران. احذف بيانات وحدات لا تحتاجها أو رقِّ الباقة."
            : "اقتربت المساحة من حد الباقة."}
        </p>
      )}
      <details className="group mt-2">
        <summary className={SUMMARY}>
          <ChevronDown className="size-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden /> ما الذي يشغل المساحة
        </summary>
        <ul className="mt-1 divide-y divide-line-soft text-sm">
          {s.by_module.slice(0, 8).map((m) => (
            <li key={m.module} className="flex items-center justify-between gap-3 py-2">
              <span className="text-ink-2">
                {m.name}
                {m.kept && <span className="ms-2 text-xs text-mute">(وحدة مُزالة، بياناتها محفوظة مؤقتًا)</span>}
              </span>
              <span className="data text-ink">{size(m.bytes)}</span>
            </li>
          ))}
        </ul>
        <p className="mt-1 flex flex-wrap items-center gap-x-3 text-xs text-mute">
          حُسبت في {date(s.measured_at)}
          <button type="button" className="font-semibold text-wine hover:underline disabled:opacity-50 pointer-coarse:min-h-11"
            disabled={q.isFetching} onClick={() => setRefresh(true)}>
            {q.isFetching ? "نحسبها…" : "احسبها من جديد"}
          </button>
        </p>
      </details>
    </div>
  );
}

/** Each computer backs up daily (#90): older than 3 days, or never, needs a look. */
function BackupAge({ at }: { at: string | null | undefined }) {
  const stale = !at || Date.now() - new Date(at).getTime() > 3 * 86_400_000;
  return <span className={stale ? "text-warn" : undefined}>{at ? `آخر نسخة احتياطية ${ago(at)}` : "لم تُسجَّل نسخة احتياطية بعد"}</span>;
}

/** A computer running a copy of the licence (#92): the owner can move the licence to it. */
function MoveLicence({ workspaceId, installationId, hostname }: { workspaceId: string; installationId: string; hostname: string | null }) {
  const [open, setOpen] = useState(false);
  const move = useAction(actions.moveLicence);
  return (
    <>
      <span className="text-warn">نسخة على جهاز آخر · لن تتجدد</span>
      <button type="button" className="text-ox hover:underline" onClick={() => setOpen(true)}>نقل الترخيص إلى هذا الجهاز</button>
      <Modal open={open} onClose={() => setOpen(false)} title="نقل الترخيص"
             description={<>يعمل الترخيص على جهاز واحد. بعد النقل يعمل على <span className="code">{hostname ?? "هذا الجهاز"}</span>، ويتوقف تجديده على الجهاز الحالي.</>}>
        {move.isError && <ErrorNote>{errorText(move.error)}</ErrorNote>}
        <ModalActions>
          <Button variant="primary" busy={move.isPending}
                  onClick={() => move.mutateAsync({ id: workspaceId, installation: installationId }).then(() => { toast.success("نُقل الترخيص"); setOpen(false); })}>
            نقل الترخيص
          </Button>
          <Button onClick={() => setOpen(false)}>إلغاء</Button>
        </ModalActions>
      </Modal>
    </>
  );
}

/** Name, address and deletion (#74). The URL name is the workspace's address. */
function records(n: number): string {
  if (n === 1) return "سجل واحد";
  if (n === 2) return "سجلان";
  return `${num(n)} ${n % 100 >= 3 && n % 100 <= 10 ? "سجلات" : "سجلًا"}`;
}

function modulesLeaving(n: number): string {
  if (n === 1) return "ستُزال وحدة لا يشغّلها النشاط الجديد";
  if (n === 2) return "ستُزال وحدتان لا يشغّلهما النشاط الجديد";
  return `ستُزال ${num(n)} ${n <= 10 ? "وحدات" : "وحدة"} لا يشغّلها النشاط الجديد`;
}

/** Changing the workspace's activity (#107): the owner asks after seeing what changes; the Mizan team decides. */
function ActivityChangeDialog({ w, onClose }: { w: WorkspaceT; onClose: () => void }) {
  const [to, setTo] = useState("");
  const [mode, setMode] = useState<"keep" | "delete">("keep");
  const [note, setNote] = useState("");
  const preview = useActivityPreview(w.id, to);
  const ask = useAction(actions.askActivityChange);
  const devs = useDeveloperActivities(true);
  const offered = useWorkspaces().data?.offered;
  const [agreed, setAgreed] = useState(false);
  const p = preview.data;
  const removable = (p?.data ?? []).filter((d) => !d.kept_always);
  const needsAgreement = !!p?.own_joining.length;
  const chosenDev = devs.data?.items.find((a) => a.id === to);

  return (
    <Modal open onClose={onClose} title="تغيير نشاط مساحة العمل"
           description="يراجع فريق ميزان الطلب ثم يطبّقه. القوائم والشاشات وطريقة عمل الوحدات تتبع النشاط الجديد.">
      <Field label="النشاط الجديد">
        <Select value={to} onChange={(e) => { setTo(e.target.value); setAgreed(false); }}>
          <option value="">اختر النشاط…</option>
          <optgroup label="من ميزان">
            {offeredSectors(offered).filter(([v]) => v !== w.sector).map(([v, l]) => (
              <option key={v} value={v}>{l}</option>
            ))}
          </optgroup>
          {!!devs.data?.items.filter((a) => a.id !== w.sector).length && (
            <optgroup label="من المطورين (راجعها فريق ميزان)">
              {devs.data.items.filter((a) => a.id !== w.sector).map((a) => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))}
            </optgroup>
          )}
        </Select>
      </Field>
      {chosenDev && (
        <p className="mt-2 text-[13px] text-ink-2">
          نشاط من المطور <span className="code" dir="ltr">{chosenDev.developer}</span> · <span className="code" dir="ltr">v{chosenDev.version}</span>
          {chosenDev.description && <> · {chosenDev.description}</>}
        </p>
      )}

      {to && preview.isPending && <p className="mt-4 text-[13px] text-mute">نجهّز ما سيتغيّر…</p>}
      {preview.isError && <ErrorNote>{errorText(preview.error)}</ErrorNote>}
      {p && (
        <div className="mt-4 grid gap-3 text-sm">
          {p.leaving.length > 0 && (
            <div className="rounded-lg bg-bad/8 px-3.5 py-2.5">
              <p className="font-semibold text-ink">{modulesLeaving(p.leaving.length)}</p>
              <p className="mt-1 text-ink-2">{p.leaving.map((m) => m.name).join("، ")}</p>
            </div>
          )}
          {p.joining.length > 0 && (
            <div className="rounded-lg bg-ok/10 px-3.5 py-2.5">
              <p className="font-semibold text-ink">ستُضاف وحدات النشاط الجديد</p>
              <p className="mt-1 text-ink-2">{p.joining.map((m) => m.name).join("، ")}</p>
            </div>
          )}
          {p.variants_changed.length > 0 && (
            <div className="rounded-lg bg-sand/60 px-3.5 py-2.5">
              <p className="font-semibold text-ink">ستعمل بطريقة النشاط الجديد</p>
              <p className="mt-1 text-ink-2">{p.variants_changed.map((m) => m.name).join("، ")}: حقولها وإعداداتها الخاصة بالنشاط الحالي تبقى محفوظة.</p>
            </div>
          )}
          {p.own_joining.length > 0 && (
            <div className="rounded-lg border border-line px-3.5 py-2.5">
              <p className="font-semibold text-ink">وحدات المطور التي ستُثبَّت</p>
              <ul className="mt-1.5 grid gap-1.5">
                {p.own_joining.map((m) => (
                  <li key={m.id} className="text-ink-2">
                    <span className="font-semibold text-ink">{m.name}</span>
                    {m.entities.length > 0 && <> · سجلات {m.entities.map((e) => `«${e}»`).join("، ")}</>}
                    <span className="block text-[13px]">
                      {m.scopes.length ? <>تصل إلى: {m.scopes.map((x) => x.text).join("، ")}</> : "لا تصل إلى بيانات أخرى في منشأتك"}
                      {m.sends_to && <> · ترسل الأحداث إلى <span className="code" dir="ltr">{m.sends_to}</span></>}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {p.own_leaving.length > 0 && (
            <p className="text-ink-2">
              ستُزال وحدات النشاط الحالي من المطور ({p.own_leaving.map((m) => m.name).join("، ")})، وتبقى سجلاتها محفوظة مخفية وتعود إن رجعت إليه.
            </p>
          )}
          {p.theme && <p className="text-ink-2">مظهر مساحة العمل خاص بالنشاط الحالي، فسيتغيّر إلى مظهر النشاط الجديد.</p>}
          {!p.leaving.length && !p.joining.length && !p.variants_changed.length && (
            <p className="text-ink-2">لن تتغيّر الوحدات المثبتة؛ تتغيّر القوائم والمصطلحات حسب النشاط الجديد.</p>
          )}

          {removable.length > 0 && (
            <fieldset>
              <legend className="mb-2 font-semibold text-ink">بيانات الوحدات التي ستُزال ({removable.map((d) => `${d.name}: ${records(d.rows)}`).join("، ")})</legend>
              <div className="grid gap-2" role="radiogroup">
                {([["keep", `احتفظ بها مخفية ${num(p.keep_days)} يومًا (تعود إن رجعت للنشاط)`], ["delete", "احذفها نهائيًا بعد أخذ نسخة"]] as const).map(([v, label]) => (
                  <label key={v} className={cn("flex cursor-pointer items-center gap-2.5 rounded-lg border p-3", mode === v ? "border-wine bg-wine-soft" : "border-line")}>
                    <input type="radio" name="data_mode" checked={mode === v} onChange={() => setMode(v)} className="accent-wine" />
                    <span className="text-ink-2">{label}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}

          <Field label="ملاحظة لفريق ميزان (اختياري)">
            <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="مثلًا: أضفنا مطبخًا وصرنا مطعمًا" />
          </Field>
          {needsAgreement && (
            <label className="flex cursor-pointer items-start gap-2.5 text-ink-2">
              <input type="checkbox" checked={agreed} onChange={(e) => setAgreed(e.target.checked)} className="mt-1 accent-wine" />
              <span>أوافق على ما تصل إليه وحدات هذا النشاط، وأثق في مطوره.</span>
            </label>
          )}
          <p className="text-[12px] text-mute">لا يتغيّر سعر باقتك. بيانات المبيعات والمخزون والعملاء والحسابات لا تُحذف أبدًا.</p>
        </div>
      )}
      {ask.isError && <ErrorNote>{errorText(ask.error)}</ErrorNote>}
      <ModalActions>
        <Button variant="primary" busy={ask.isPending} disabled={!p || (needsAgreement && !agreed)}
                onClick={() => ask.mutateAsync({ id: w.id, to, data_mode: mode, note: note.trim() || undefined })
                  .then(() => { toast.success("أُرسل الطلب إلى فريق ميزان"); onClose(); })}>
          أرسل الطلب
        </Button>
        <Button variant="ghost" onClick={onClose}>إلغاء</Button>
      </ModalActions>
    </Modal>
  );
}

function ActivitySection({ w }: { w: WorkspaceT }) {
  const q = useActivityChange(w.id);
  const cancel = useAction(actions.cancelActivityChange);
  const [asking, setAsking] = useState(false);
  const c = q.data?.change;
  const open = c?.status === "requested";
  const onSite = w.deployment_mode !== "cloud_saas";

  return (
    <div className="mt-6 border-t border-line-soft pt-5">
      <h3 className="text-sm font-semibold text-ink">النشاط التجاري</h3>
      <p className="mt-1 text-sm text-ink-2">{sectorLabel(w.sector, w.sector_name)}</p>
      {open && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg bg-warn/12 px-3.5 py-2.5 text-[13px] text-ink-2">
          <span>طلبت التحويل إلى «{sectorLabel(c.to.id, c.to.name)}» في {date(c.created_at)}، والطلب قيد مراجعة فريق ميزان.</span>
          <Button size="sm" variant="ghost" busy={cancel.isPending} onClick={() => cancel.mutateAsync(w.id).then(() => toast.success("أُلغي الطلب"))}>
            إلغاء الطلب
          </Button>
        </div>
      )}
      {c?.status === "rejected" && (
        <p className="mt-3 rounded-lg bg-sand/60 px-3.5 py-2.5 text-[13px] text-ink-2">
          لم يُقبل طلب التحويل إلى «{sectorLabel(c.to.id, c.to.name)}»{c.decision_note ? `: ${c.decision_note}` : "."}
        </p>
      )}
      {c?.status === "applied" && c.decided_at && (
        <p className="mt-3 text-[13px] text-mute">تحوّلت من «{sectorLabel(c.from.id, c.from.name)}» إلى «{sectorLabel(c.to.id, c.to.name)}» في {date(c.decided_at)}.</p>
      )}
      {onSite ? (
        <p className="mt-1 text-[13px] text-mute">تغيير نشاط النسخ المثبتة على أجهزتك يتم عن طريق الدعم.</p>
      ) : (
        !open && (
          <Button size="sm" className="mt-3" disabled={w.status === "suspended" || q.isPending} onClick={() => setAsking(true)}>
            تغيير النشاط
          </Button>
        )
      )}
      {asking && <ActivityChangeDialog w={w} onClose={() => setAsking(false)} />}
    </div>
  );
}

function Settings({ w, staff }: { w: WorkspaceT; staff: number }) {
  const navigate = useNavigate();
  const [name, setName] = useState(w.name);
  const [slug, setSlug] = useState(w.slug ?? "");
  const [error, setError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [typed, setTyped] = useState("");
  const save = useAction(actions.updateWorkspace);
  const remove = useAction(actions.deleteWorkspace);
  const { open, opening } = useOpenWorkspace();
  const slugChanged = !!w.slug && slug !== w.slug;
  const dirty = name.trim() !== w.name || slugChanged;
  const isTrial = w.plan === "trial";

  function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    save.mutateAsync({ id: w.id, name: name.trim() !== w.name ? name.trim() : undefined, slug: slugChanged ? slug : undefined })
      .then(() => toast.success("تم الحفظ"), (err) => setError(errorText(err)));
  }

  return (
    <>
      <form onSubmit={submit} className="grid max-w-lg gap-4">
        <Field label="اسم مساحة العمل">
          <Input value={name} onChange={(e) => setName(e.target.value)} required minLength={2} maxLength={128} />
        </Field>
        {w.slug && (
          <Field
            label="الرابط"
            hint={slugChanged
              ? <span className="text-warn">
                  الرابط القديم سيفتح الجديد، ويسجّل فريقك الدخول فيه مرة واحدة. لو على جهاز كاشير مبيعات تمت بدون إنترنت ولم تُرسل بعد، افتحه على الرابط القديم مرة واحدة وهو متصل حتى تُرسل.
                </span>
              : <span className="code" dir="ltr">{workspaceUrl(slug || "…").replace(/^https?:\/\//, "").replace(/\/$/, "")}</span>}
          >
            <Input value={slug} onChange={(e) => setSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""))}
                   dir="ltr" className="code text-start" minLength={3} maxLength={48} required />
          </Field>
        )}
        {error && <ErrorNote>{error}</ErrorNote>}
        <div>
          <Button type="submit" variant="primary" busy={save.isPending} disabled={!dirty}>حفظ</Button>
        </div>
      </form>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-5">
        <p className="text-sm text-ink-2">
          {staff} {staff === 1 ? "مستخدم" : "مستخدمين"} في مساحة العمل. تُدار الحسابات والصلاحيات من داخل النظام.
        </p>
        {w.deployment_mode === "cloud_saas" && (
          <Button size="sm" busy={opening === w.id} disabled={w.status === "suspended"} onClick={() => open(w, "/settings/staff")}>
            إدارة الموظفين
          </Button>
        )}
      </div>

      <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line-soft pt-5">
        <div>
          <h3 className="text-sm font-semibold text-ink">استوديو التخطيط</h3>
          <p className="mt-1 text-[13px] text-mute">رتّب قوائم النظام وشاشته الرئيسية لكل دور — مسودة تُحفظ تلقائيًا ثم تُنشر لفريقك.</p>
        </div>
        <Button size="sm" onClick={() => navigate(`/workspaces/${w.id}/layout`)}>فتح الاستوديو</Button>
      </div>

      <ActivitySection w={w} />

      <div className="mt-6 border-t border-line-soft pt-5">
        <h3 className="text-sm font-semibold text-ink">حذف مساحة العمل</h3>
        {isTrial ? (
          <>
            <p className="mt-1 text-[13px] text-mute">يحذف كل بياناتها وملفاتها نهائيًا، ولا يمكن التراجع.</p>
            <Button size="sm" variant="danger" className="mt-3" onClick={() => { setTyped(""); setDeleting(true); }}>
              حذف مساحة العمل
            </Button>
          </>
        ) : (
          <p className="mt-1 text-[13px] text-mute">مساحات العمل المدفوعة تُغلق عن طريق الدعم، حتى لا يضيع ما دفعت مقابله.</p>
        )}
      </div>

      <Modal open={deleting} onClose={() => setDeleting(false)} title="حذف مساحة العمل نهائيًا"
             description={<>اكتب اسمها <b className="text-ink">{w.name}</b> للتأكيد.</>}>
        <Input value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="اسم مساحة العمل للتأكيد" autoFocus />
        {remove.isError && <ErrorNote>{errorText(remove.error)}</ErrorNote>}
        <ModalActions>
          <Button variant="danger" busy={remove.isPending} disabled={typed !== w.name}
                  onClick={() => remove.mutateAsync({ id: w.id, confirm: typed }).then(() => { toast.success("حُذفت مساحة العمل"); navigate("/"); })}>
            حذف نهائيًا
          </Button>
          <Button onClick={() => setDeleting(false)}>إلغاء</Button>
        </ModalActions>
      </Modal>
    </>
  );
}

export default function Workspace() {
  const { id = "" } = useParams();
  const q = useWorkspace(id);
  const me = useMe();
  const { open, opening } = useOpenWorkspace();
  const [params] = useSearchParams();
  const [plans, setPlans] = useState(params.has("plan"));

  if (q.isPending || !me.data) return <PageSkeleton />;
  if (q.isError) return <LoadError error={q.error} retry={() => q.refetch()} />;
  const { workspace: w, quotas, invoices, installations } = q.data;
  const onPrem = w.deployment_mode !== "cloud_saas";
  // On a trial, or with a week left or none, the plans and how to pay are at the top. Otherwise they wait for his click.
  const due = w.plan === "trial" || !!paidState(w.paid_days_left);
  const plansShown = due || plans;

  return (
    <div className="grid grid-cols-1 gap-6">
      <div>
        <Link to="/" className="mb-2 inline-flex items-center gap-1 text-[13px] text-mute hover:text-ink">
          <ChevronRight className="size-4" /> مساحات العمل
        </Link>
        <header>
          <h1 className="title text-2xl leading-tight text-ink">{w.name}</h1>
          <p className="mt-1 text-sm text-mute">{sectorLabel(w.sector, w.sector_name)}</p>
        </header>
        {w.status === "suspended" && (
          <p className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">
            مساحة العمل هذه موقوفة من إدارة ميزان، ولا يستطيع أحد الدخول إليها. تواصل مع الدعم لإعادة تفعيلها.
          </p>
        )}
      </div>

      <CurrentPlan w={w} invoices={invoices}>
        {onPrem ? (
          <DownloadButton workspace={w} />
        ) : (
          <Button variant="primary" busy={opening === w.id} disabled={w.status === "suspended"} onClick={() => open(w)}>
            افتح النظام <ArrowUpLeft />
          </Button>
        )}
        {!due && (
          <Button aria-expanded={plansShown} onClick={() => setPlans(!plansShown)}>
            غيّر باقتك أو جدّدها <ChevronDown className={cn("transition-transform", plansShown && "rotate-180")} />
          </Button>
        )}
      </CurrentPlan>

      {plansShown && <Plans w={w} me={me.data} />}

      {onPrem ? (
        <Panel title="الترخيص والأجهزة" aside={MODE[w.deployment_mode].label}>
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={LICENCE_STATUS[w.licence?.status ?? "none"].tone}>{LICENCE_STATUS[w.licence?.status ?? "none"].label}</Badge>
            {w.licence?.valid_until && <span className="text-sm text-ink-2">حتى {date(w.licence.valid_until)}</span>}
          </div>
          <p className="mt-2 text-[13px] leading-relaxed text-mute">
            الدفع يمدّد الترخيص حتى نهاية الفترة المدفوعة. يتجدد على الجهاز تلقائيًا عند اتصاله بالإنترنت.
          </p>
          {installations.length ? (
            <ul className="mt-4 divide-y divide-line-soft border-t border-line-soft">
              {installations.map((i) => (
                <li key={i.id} className="flex items-baseline justify-between gap-3 py-2.5 text-sm">
                  <span className="min-w-0">
                    <span className="code text-ink">{i.hostname ?? "جهاز"}</span>
                    <span className="text-xs text-mute"> · {i.os ?? "—"}{i.app_version && ` · v${i.app_version}`}</span>
                    {i.update_to && (
                      <span className="mt-0.5 block text-xs text-warn">
                        يتوفر الإصدار {i.update_to}: من هذا الجهاز شغّل <span className="code" dir="ltr">mizan-server update</span> كمسؤول. يأخذ نسخة احتياطية أولًا ويرجع تلقائيًا لو فشل.
                      </span>
                    )}
                  </span>
                  <span className="flex shrink-0 flex-col items-end gap-1 text-xs text-mute">
                    <span>آخر اتصال {ago(i.last_seen_at)}</span>
                    <BackupAge at={i.last_backup_at} />
                    {i.licensed ? (
                      installations.length > 1 && <Badge tone="ok">عليه الترخيص</Badge>
                    ) : (
                      <MoveLicence workspaceId={w.id} installationId={i.id} hostname={i.hostname} />
                    )}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-4 rounded-lg bg-sand/60 px-3 py-2.5 text-sm text-ink-2">لم يُثبَّت البرنامج على أي جهاز بعد.</p>
          )}
        </Panel>
      ) : (
        <Panel title="الاستخدام">
          <div className="grid gap-5 sm:grid-cols-2 sm:gap-x-10">
            <Meter label="المستخدمون" limit="max_users" used={quotas.users.used} max={quotas.users.max} />
            <Meter label="الفروع" limit="max_branches" used={quotas.branches.used} max={quotas.branches.max} />
            <div>
              <Meter label="فواتير البيع المؤكدة هذا الشهر" limit="max_monthly_sales" used={quotas.monthly_sales.used} max={quotas.monthly_sales.max} near={!!quotas.monthly_sales.notice} />
              {quotas.monthly_sales.notice && (
                <p role="status" className="mt-2 rounded-lg bg-sand/60 px-3 py-2.5 text-sm leading-relaxed text-ink-2">
                  {quotas.monthly_sales.used > quotas.monthly_sales.max ? "تجاوزت حد فواتير الباقة هذا الشهر."
                    : quotas.monthly_sales.notice === "reached" ? "وصلت إلى حد فواتير الباقة هذا الشهر." : "اقتربت من حد فواتير الباقة هذا الشهر."}{" "}
                  البيع مستمر ولا يتوقف. لو كان هذا حجم مبيعاتك كل شهر، فباقة أكبر تناسبك.
                </p>
              )}
            </div>
            <Storage id={w.id} />
          </div>
        </Panel>
      )}

      <Panel title="فواتير مساحة العمل" flush>
        <InvoiceTable invoices={invoices} />
      </Panel>

      <details className="group rounded-2xl border border-line bg-card shadow-xs">
        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3.5 [&::-webkit-details-marker]:hidden">
          <div>
            <h2 className="text-[15px] font-bold text-ink">إعدادات مساحة العمل</h2>
            <p className="mt-0.5 text-[13px] text-mute group-open:hidden">الاسم والرابط، والموظفون، والقوائم، والنشاط، والحذف</p>
          </div>
          <ChevronDown className="size-5 shrink-0 text-mute transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <div className="border-t border-line-soft p-5">
          <Settings key={`${w.name}|${w.slug}`} w={w} staff={quotas.users.used} />
        </div>
      </details>
    </div>
  );
}
