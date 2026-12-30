import { type ReactNode, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Printer } from "lucide-react";
import { useAuth } from "@/stores/auth";
import { businessName } from "@/lib/businessName";
import { dateTime, formatTime } from "@/lib/format";
import { MizanLogo } from "@/components/MizanLogo";
import { Button, ConfirmDialog, ErrorBox, Spinner } from "@/components/ui";
import { buttonVariants } from "@/components/kit/button";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { TenantLink, useTenantNav } from "@app/lib/tenant";
import { type Choice, LAST, type Place, PLACES, printApi, type Width } from "../api";
import { LastPapers } from "../components/LastPapers";
import { Option, Slip, Tell, WidthOptions } from "../components/parts";
import { device, keepChoice, keptChoice, type Station, useStation } from "../station";
import "../printingStrings";

const MAIN = "h-14 flex-1 gap-2 text-[17px] font-semibold";
const SIDE = "h-12 px-4 text-base";
const ACTS = "flex gap-3 max-lg:sticky max-lg:bottom-0 max-lg:-mx-4 max-lg:border-t max-lg:border-border max-lg:bg-background max-lg:p-4";
const H1 = "text-[26px] leading-snug font-bold lg:text-[34px]";
const LEAD = "mt-1.5 max-w-[46ch] text-[17px] text-muted-foreground";
const H2 = "mb-2.5 text-[17px] font-semibold";
const WAITED = ["ورقة مستنية من {when}", "ورقتين مستنيين من {when}", "{n} ورقات مستنيين من {when}", "{n} ورقة مستنيين من {when}"];

/** Over the whole window: it is left open beside the printer, and read from two metres away. The app behind
 * it can't be seen, so the keyboard doesn't reach it either. The shop's name leads home; once the device prints for a
 * place, leaving stops its papers, so it asks first (`idle`: it prints for none). */
function Frame({ side, idle, children }: { side: ReactNode; idle?: boolean; children: ReactNode }) {
  const { locale, t } = useErpText();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  const [leaving, setLeaving] = useState(false);
  const tenant = useAuth((s) => s.tenant);
  const who = <><MizanLogo variant="icon" size="md" /><bdi>{businessName(tenant?.login_config, tenant?.name, locale === "ar")}</bdi></>;
  useEffect(() => {
    const app = document.getElementById("root");
    app?.setAttribute("inert", "");
    return () => app?.removeAttribute("inert");
  }, []);
  return createPortal(
    <div className="fixed inset-0 z-40 overflow-auto bg-background text-foreground lg:grid lg:overflow-hidden lg:has-[>aside]:grid-cols-[minmax(0,1fr)_428px]">
      <main className="flex flex-col px-4 pt-3 lg:overflow-auto lg:px-10 lg:pt-6 lg:pb-8">
        <TenantLink to="/" className="flex min-h-11 w-fit items-center gap-3 text-muted-foreground" title={t("ارجع للبرنامج")}
                    onClick={(e) => { if (idle) return; e.preventDefault(); setLeaving(true); }}>{who}</TenantLink>
        <ConfirmDialog open={leaving} onClose={() => setLeaving(false)} onConfirm={() => navigate(tenantTo("/"))} danger={false}
                       title={t("تخرج من هنا؟")} message={t("لو خرجت، الورق هيستنى لحد ما ترجع.")} confirmLabel={t("اخرج")} backLabel={t("خليك هنا")} />
        <div className="grid w-full max-w-[560px] gap-6 py-5 lg:m-auto lg:gap-7 lg:py-6">{children}</div>
      </main>
      {side && <aside className="flex flex-col border-border bg-card p-4 max-lg:border-t lg:overflow-auto lg:border-s lg:px-5 lg:py-6">{side}</aside>}
    </div>, document.body,
  );
}

function Start({ places, width, now, busy, error, onTest, onBack }: {
  places: Place[]; width: Width; now: Choice | null; busy: boolean; error: Error | null; onTest: (c: Choice) => void; onBack?: () => void;
}) {
  const { t } = useErpText();
  const branches = [...new Map(places.map((p) => [p.branch_id, p.branch]))];
  const only = (branch: string) => { const here = places.filter((p) => p.branch_id === branch); return here.length === 1 ? [here[0].id] : []; };
  const kept = now && branches.some(([id]) => id === now.branch_id) ? now : null;
  const [branch, setBranch] = useState(kept?.branch_id ?? (branches.length === 1 ? branches[0][0] : ""));
  const [picked, setPicked] = useState<string[]>(kept?.places ?? (branches.length === 1 ? only(branches[0][0]) : []));
  const [paper, setPaper] = useState<Width>(kept?.width ?? width);
  const here = places.filter((p) => p.branch_id === branch);
  const chosen = here.filter((p) => picked.includes(p.id));
  return (
    <Frame idle={!now} side={<Slip width={paper} places={chosen.map((p) => p.name).join(t("، "))} />}>
      <div>
        <h1 className={H1}>{t("اطبع من الجهاز ده")}</h1>
        <p className={LEAD}>{t("هيطبع ورق المكان اللي تختاره على الطابعة الموصولة بيه، طول ما الصفحة دي مفتوحة.")}</p>
      </div>
      {branches.length > 1 && (
        <div>
          <h2 className={H2}>{t("الجهاز ده في أنهي فرع؟")}</h2>
          <div role="radiogroup" aria-label={t("الجهاز ده في أنهي فرع؟")} className="grid grid-cols-2 gap-2">
            {branches.map(([id, name]) => <Option key={id} type="radio" name="branch" checked={branch === id} onChange={() => { setBranch(id); setPicked(only(id)); }}>{name}</Option>)}
          </div>
        </div>
      )}
      {branch && (
        <div>
          <h2 className={H2}>{t("بيطبع لمين؟")}</h2>
          <div className="grid gap-2">
            {here.map((p) => (
              <Option key={p.id} type="checkbox" checked={picked.includes(p.id)} note={p.on && p.device !== device() ? t("جهاز تاني بيطبعله دلوقتي") : undefined}
                      onChange={(on) => setPicked(on ? [...picked, p.id] : picked.filter((x) => x !== p.id))}>{p.name}</Option>
            ))}
          </div>
        </div>
      )}
      <div><h2 className={H2}>{t("عرض الورق")}</h2><WidthOptions name="width" width={paper} onChange={setPaper} /></div>
      {error && <ErrorBox message={error.message} />}
      <div className={ACTS}>
        {onBack && <Button type="button" variant="outline" className={`${MAIN} max-w-40`} onClick={onBack}>{t("ارجع")}</Button>}
        <Button type="button" className={MAIN} disabled={!chosen.length || busy} onClick={() => onTest({ branch_id: branch, places: chosen.map((p) => p.id), width: paper })}>
          {busy ? <Spinner /> : <Printer className="size-6" />}{t("اطبع ورقة تجربة")}
        </Button>
      </div>
    </Frame>
  );
}

/** Whether the page prints, and what it waits for. */
function Running({ choice, places, station, onTest, onChange, onWindow }: {
  choice: Choice; places: Place[]; station: Station; onTest: () => void; onChange: () => void; onWindow: () => void;
}) {
  const { t, tf } = useErpText();
  const { turn, printing, byHand, cut, refused } = station;
  const name = (id: string) => places.find((p) => p.branch_id === choice.branch_id && p.id === id)?.name ?? "";
  const names = (ids: string[]) => ids.map(name).filter(Boolean).join(t("، "));
  const branch = places.find((p) => p.branch_id === choice.branch_id)?.branch;
  const settle = useMutation({ mutationFn: (print: boolean) => printApi.old(choice, print), onSuccess: station.ask });
  const away = turn?.elsewhere ?? [], resting = away.length === choice.places.length;
  const since = turn?.old_since;
  const today = !!since && new Date(since).toDateString() === new Date().toDateString();
  return (
    <Frame side={<LastPapers choice={choice} onAgain={station.ask} />}>
      {turn && turn.old > 0 && since && (
        <Tell say={tf(WAITED[countForm(turn.old)], { n: turn.old, when: (today ? formatTime(since) : dateTime(since)).replace(/ (?=\S+$)/, "\u00a0") })} more={t("الجهاز كان مقفول. اللي جاي بيطلع عادي.")}>
          <Button type="button" variant="outline" className={`${SIDE} text-foreground`} disabled={settle.isPending} onClick={() => settle.mutate(false)}>{t("مش محتاجينهم")}</Button>
          <Button type="button" variant="outline" className={`${SIDE} text-foreground`} disabled={settle.isPending} onClick={() => settle.mutate(true)}>{t("اطبعهم")}</Button>
        </Tell>
      )}
      {settle.error && <ErrorBox message={settle.error.message} />}
      {away.length > 0 && (
        <Tell say={tf(away.length > 1 ? "{place}: بيتطبعلهم من جهاز تاني دلوقتي" : "{place} بيتطبعله من جهاز تاني دلوقتي", { place: names(away) })} more={t("الجهاز ده هيكمّل لوحده لو التاني اتقفل.")}>
          <Button type="button" variant="outline" className={`${SIDE} text-foreground`} onClick={station.take}>{t("اطبع من هنا")}</Button>
        </Tell>
      )}
      {byHand && (
        <Tell say={t("بيفتح شباك طباعة مع كل ورقة")} more={printing ? t("ورقة واحدة مستنية حد يدوس «طباعة».") : undefined}>
          <Button type="button" variant="outline" className={`${SIDE} text-foreground`} onClick={onWindow}>{t("شيل الشباك")}</Button>
        </Tell>
      )}
      <div className="grid gap-1">
        <h1 className="text-4xl leading-tight font-bold lg:text-[52px]"><bdi>{names(choice.places)}</bdi></h1>
        <p className="text-[19px] text-muted-foreground">{t(resting ? "الجهاز ده مستني" : "الورق بيطلع من الجهاز ده")}{branch && <> · <bdi>{branch}</bdi></>}</p>
        <p role="status" className="mt-3 text-[19px] font-semibold lg:mt-5 lg:text-[22px]">
          {refused ? <span className="text-destructive-ink">{refused}</span>
            : cut ? <span className="text-destructive-ink">{t("مفيش اتصال. الورق هيطلع أول ما يرجع.")}</span>
              : printing ? <span className="inline-flex items-center gap-3"><Printer className="size-6.5" />{tf("بيطبع {name}", { name: printing })}</span>
                : turn && !resting && !turn.waiting && !turn.old ? <span className="inline-flex items-center gap-3 text-success-ink"><Check className="size-6.5" />{t("مفيش ورق مستني")}</span> : null}
        </p>
      </div>
      <p className="text-[15px] text-muted-foreground">{t("سيب الصفحة دي مفتوحة. لو اتقفلت، الورق هيستنى لحد ما تفتحها.")}</p>
      <div className="flex flex-wrap gap-3 max-lg:*:flex-1">
        <Button type="button" variant="outline" className={SIDE} onClick={onTest}><Printer className="size-5" />{t("ورقة تجربة")}</Button>
        <Button type="button" variant="outline" className={SIDE} onClick={onChange}>{t("غيّر الفرع أو المكان")}</Button>
      </div>
    </Frame>
  );
}

const Steps = ({ children }: { children: ReactNode }) => <ol className="grid gap-5 text-[17px] [counter-reset:s] *:grid *:grid-cols-[36px_1fr] *:gap-x-3 *:gap-y-2 *:[counter-increment:s] *:before:text-2xl *:before:leading-tight *:before:font-bold *:before:text-primary *:before:content-[counter(s)] *:*:col-start-2">{children}</ol>;

/** The line that starts Chrome so that it prints without its window. Not seen yet on a real printer, and the page says so. */
function NoWindow({ side, onBack }: { side: ReactNode; onBack: () => void }) {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const [copied, setCopied] = useState(false);
  const line = `"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" --kiosk-printing --user-data-dir="%LOCALAPPDATA%\\MizanPrint" --app=${location.origin}${tenantTo("/print")}`;
  const copy = async () => { try { await navigator.clipboard.writeText(line); setCopied(true); } catch { setCopied(false); } };
  return (
    <Frame side={side}>
      <div><h1 className={H1}>{t("خلّي الورق يطلع من غير شباك")}</h1><p className={LEAD}>{t("مرة واحدة بس، على كمبيوتر ويندوز عليه جوجل كروم.")}</p></div>
      <Tell more={t("لسه ما جرّبناش الخطوات دي على طابعة حقيقية. لو الشباك فضل يفتح، دوس «طباعة» مع كل ورقة.")} />
      <Steps>
        <li><p>{t("من إعدادات ويندوز، خلّي طابعة الورق الصغير هي الأساسية (Default).")}</p></li>
        <li>
          <p>{t("كليك يمين على سطح المكتب، واختار New ثم Shortcut، والصق السطر ده:")}</p>
          <code dir="ltr" className="block rounded-lg border border-border bg-card px-3.5 py-3 text-start font-mono text-sm break-all select-all">{line}</code>
          <Button type="button" variant="outline" className={`${SIDE} w-fit`} onClick={() => void copy()}>{copied ? <><Check className="size-5" />{t("اتنسخ")}</> : t("انسخ السطر")}</Button>
        </li>
        <li><p>{t("افتح ميزان من الاختصار ده كل يوم. أول مرة هيطلب منك تسجّل دخول.")}</p></li>
      </Steps>
      <div className={ACTS}><Button type="button" variant="outline" className={MAIN} onClick={onBack}>{t("ارجع")}</Button></div>
    </Frame>
  );
}

export default function StationPage() {
  const { t, locale } = useErpText();
  const qc = useQueryClient();
  const shop = useAuth((s) => s.tenant?.slug ?? "");
  const [choice, setChoice] = useState<Choice | null>(() => keptChoice(shop));
  const [step, setStep] = useState<"start" | "asked" | "no" | "on" | "window">(choice ? "on" : "start");
  const places = useQuery({ queryKey: PLACES, queryFn: printApi.places, staleTime: 0 });
  const station = useStation(choice, () => void qc.invalidateQueries({ queryKey: LAST }));
  const test = useMutation({
    mutationFn: (c: Choice) => printApi.test(c, locale),
    // Asking for a paper here says that this is the device to print it.
    onSuccess: (_, c) => { station.take(); setChoice(c); setStep("asked"); },
  });
  const works = useMutation({
    mutationFn: (yes: boolean) => printApi.works(choice!, yes),
    onMutate: (yes) => { if (yes) keepChoice(shop, choice!); setStep(yes ? "on" : "no"); },
  });

  if (!places.data) return <Frame idle={!choice} side={null}>{places.error ? <ErrorBox message={places.error.message} /> : <Spinner />}</Frame>;
  const all = places.data.places;
  if (!all.length) return (
    <Frame idle side={null}>
      <div><h1 className={H1}>{t("مفيش حاجة تتطبع من هنا لسه")}</h1><p className={LEAD}>{t("المكان بيظهر هنا لما يبقى ليه ورق، ويكون من شغلك.")}</p></div>
      <TenantLink to="/" className={buttonVariants({ className: `${SIDE} w-fit` })}>{t("ارجع للبرنامج")}</TenantLink>
    </Frame>
  );
  if (step === "start" || !choice) {
    return <Start places={all} width={places.data.width} now={choice} busy={test.isPending} error={test.error} onTest={(c) => test.mutate(c)} onBack={choice ? () => setStep("on") : undefined} />;
  }
  const slip = <Slip width={choice.width} places={all.filter((p) => p.branch_id === choice.branch_id && choice.places.includes(p.id)).map((p) => p.name).join(t("، "))} />;
  if (step === "asked") return (
    <Frame side={slip}>
      <div><h1 className={H1}>{t("طلعت؟")}</h1><p className={LEAD}>{t("بص على الطابعة. الورقة لازم تبقى زي اللي في الصورة، وكلامها كله باين.")}</p></div>
      {station.refused && <ErrorBox message={station.refused} />}
      <div className={ACTS}>
        <Button type="button" variant="outline" className={MAIN} onClick={() => works.mutate(false)}>{t("لأ")}</Button>
        <Button type="button" className={MAIN} onClick={() => works.mutate(true)}>{t("أيوه، طلعت")}</Button>
      </div>
    </Frame>
  );
  if (step === "no") return (
    <Frame side={slip}>
      <h1 className={H1}>{t("جرّب دول بالترتيب")}</h1>
      <Steps>
        <li><p>{t("الطابعة منوّرة، وفيها ورق، وموصولة بالجهاز ده.")}</p></li>
        <li><p>{t("فتح شباك طباعة؟ اختار منه طابعة الورق الصغير ودوس «طباعة».")}</p></li>
        <li><p>{t("الكلام مقطوع من الجنب؟ غيّر عرض الورق.")}</p><WidthOptions name="again" width={choice.width} onChange={(width) => setChoice({ ...choice, width })} /></li>
      </Steps>
      {test.error && <ErrorBox message={test.error.message} />}
      <div className={ACTS}><Button type="button" className={MAIN} disabled={test.isPending} onClick={() => test.mutate(choice)}><Printer className="size-6" />{t("اطبع ورقة تجربة تاني")}</Button></div>
    </Frame>
  );
  if (step === "window") return <NoWindow side={slip} onBack={() => setStep("on")} />;
  return <Running choice={choice} places={all} station={station} onTest={() => test.mutate(choice)} onChange={() => { void places.refetch(); setStep("start"); }} onWindow={() => setStep("window")} />;
}
