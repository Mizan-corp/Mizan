// The shop's own sign-in page, in the look its owner chose (Settings, «صفحة الدخول»).
import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ApiError, api } from "@/lib/api";
import { businessName } from "@/lib/businessName";
import { errorWords } from "@/lib/errorWords";
import { useAuth, type TenantInfo, type User } from "@/stores/auth";
import { sound } from "@/lib/sound";
import { useTranslation } from "@/i18n";
import { IS_ON_PREMISE } from "@app/lib/deployment";
import { useErpText } from "@app/lib/erpStrings";
import { HOST_WORKSPACE } from "@app/lib/tenant";
import { LanCertificateHelp } from "@app/components/LanCertificateHelp";
import { coloursOf, lookOf } from "../components/signin/looks";
import { forgetPerson, peopleHere, rememberPerson, type Person } from "../components/signin/people";
import { SignInFrame } from "../components/signin/SignInFrame";
import { ChooseName, Face, SignInForm } from "../components/signin/SignInParts";

const auth = () => useAuth.getState();

// What the server says when it refuses (app/platform/auth/services/auth.py, app/dependencies.py), read from the error's
// `raw`: its `message` is in the page's language. tests/test_refusals_english.py fails if either is written otherwise there.
const STOPPED = "دخولك متوقّف. كلّم صاحب المحل.";
const SHOP_STOPPED = "تم إيقاف مساحة العمل هذه مؤقتًا من إدارة منصة ميزان. تواصل مع الدعم لإعادة تفعيلها.";

interface LoginResponse {
  access_token: string;
  user_id: string;
  username: string;
  full_name: string;
  role: User["role"];
}

export interface LoginPageProps {
  tenant?: TenantInfo | null;
  tenantSlug?: string;
  onSuccess?: () => void;
}

/** A failed sign-in, as a sentence with its number apart (the page can be read in either language), or as the server's
 * own words with their `status`. */
interface Why { say: string; n?: string; status?: number }
function whyNot(err: unknown, person: boolean): Why {
  if (!(err instanceof ApiError)) return { say: "حصلت مشكلة عندنا. جرّب تاني بعد شوية." };
  if (err.status === 0) return { say: IS_ON_PREMISE ? "الجهاز ده مش واصل لجهاز ميزان الرئيسي. اتأكد إنه شغّال وجرّب تاني." : "مفيش اتصال. شيّك على النت وجرّب تاني." };
  if (err.status === 429) {
    const n = /بعد (\d+) ثانية/.exec(err.raw)?.[1];
    return n ? { say: "محاولات كتير. استنى {n} ثانية وجرّب تاني.", n } : { say: "محاولات كتير. استنى دقيقة وجرّب تاني." };
  }
  if (err.status >= 500) return { say: "حصلت مشكلة عندنا. جرّب تاني بعد شوية." };
  if (err.status === 401) return { say: person ? "كلمة السر غلط. جرّب تاني." : "اسم المستخدم أو كلمة السر غلط." };
  if (err.raw === SHOP_STOPPED) return { say: "المحل متوقّف على ميزان دلوقتي. كلّم صاحب المحل." };
  return { say: err.raw, status: err.status };
}

function SignIn({ tenant, slug, name, onSuccess }: { tenant?: TenantInfo | null; slug?: string; name: string; onSuccess?: () => void }) {
  const { t, tf, named, en } = useErpText();
  const { toggleLocale } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const handed = (location.state ?? {}) as { notice?: string; username?: string };

  const config = tenant?.login_config;
  const look = lookOf(config?.look);
  const shop = tenant?.id;
  const [people, setPeople] = useState(() => (look === "people" ? peopleHere(shop) : []));
  // Whose password is asked for; "other" asks for a username too; null shows the names.
  const [who, setWho] = useState<Person | "other" | null>(() =>
    !people.length ? "other" : handed.username ? people.find((p) => p.username === handed.username) ?? "other" : null);
  const person = who && who !== "other" ? who : undefined;

  const [username, setUsername] = useState(handed.username ?? "");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Why | null>(null);
  const [notice, setNotice] = useState<{ say: string; name: string } | null>(handed.notice ? { say: handed.notice, name: "" } : null);

  const heading = useRef<HTMLHeadingElement>(null);
  const before = useRef(who);
  useEffect(() => {
    // The names again: a keyboard or a screen reader starts from their heading. A form focuses its own box.
    if (who === null && before.current !== null) heading.current?.focus();
    before.current = who;
  }, [who]);

  function go(next: Person | "other" | null) {
    setWho(next);
    setPassword("");
    setUsername("");
    setError(null);
    setNotice(null);
  }

  function takeOff(p: Person) {
    const left = forgetPerson(shop, p.username);
    setPeople(left);
    go(left.length ? null : "other");
    setNotice({ say: "{name} اتشال من الجهاز ده.", name: p.name });
  }

  async function submit() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      sound.click();
      const r = await api.post<LoginResponse>("/auth/login", {
        username: person?.username ?? username, password, tenant_slug: slug,
      });
      auth().setToken(r.access_token);
      try {
        const me = await api.get<User & { tenant?: TenantInfo }>("/auth/me");
        if (look === "people") rememberPerson(shop, me);
        auth().setUser(me);
        if (me.tenant) auth().setTenant(me.tenant);
      } catch (meErr) {
        auth().logout();
        throw meErr;
      }
      sound.success();
      if (onSuccess) onSuccess();
      else {
        const prefix = HOST_WORKSPACE || !slug ? "/" : location.pathname.startsWith("/c/") ? `/c/${slug}` : `/${slug}`;
        navigate(prefix, { replace: true });
      }
    } catch (err) {
      sound.error();
      if (person && err instanceof ApiError && err.raw === STOPPED) {
        // Their name goes from this device, and the page says why where they are sent.
        const left = forgetPerson(shop, person.username);
        setPeople(left);
        go(left.length ? null : "other");
      }
      setError(whyNot(err, !!person));
    } finally {
      setBusy(false);
    }
  }

  const said = error && (error.status ? errorWords(error.status, { detail: error.say }, en) : tf(error.say, { n: error.n ?? "" }));
  const note = notice && tf(notice.say, { name: notice.name });
  const form = (
    <SignInForm person={person} username={username} password={password} busy={busy} error={said} notice={note}
      onUsername={setUsername} onPassword={setPassword} onSubmit={submit} />
  );

  return (
    <SignInFrame
      look={look}
      shop={{
        name, logo: config?.logo_url || tenant?.logo_url, cover: config?.cover_url,
        title: config?.login_title, subtitle: config?.login_subtitle, support: config?.support_contact,
        credited: config?.show_powered_by !== false,
        colours: coloursOf(config?.primary_color, tenant?.theme?.colors?.light?.primary),
      }}
      language={<button type="button" className="si-lang" lang={en ? "ar" : "en"} onClick={toggleLocale}>{en ? "العربية" : "English"}</button>}
      help={IS_ON_PREMISE && <LanCertificateHelp />}
    >
      {look !== "people" ? form : who === null ? (
        <ChooseName people={people} greeting={config?.login_title || config?.login_subtitle} said={said} note={note} heading={heading}
          onPick={go} onOther={() => go("other")} />
      ) : (
        <div className="si-one">
          {person ? (
            <>
              <Face person={person} />
              <h1 dir="auto">{person.name}</h1>
              {person.role && <p className="si-job" dir="auto">{named(person.role, person.role_en)}</p>}
            </>
          ) : (
            <>
              <h1 dir="auto">{config?.login_title || t("سجّل دخولك")}</h1>
              {config?.login_subtitle && <p className="si-hello" dir="auto">{config.login_subtitle}</p>}
            </>
          )}
          {form}
          {people.length > 0 && (
            <div className="si-after">
              <button type="button" className="si-link" onClick={() => go(null)}>{person ? t("مش أنا") : t("ارجع للأسماء")}</button>
              {person && <button type="button" className="si-link si-quiet" onClick={() => takeOff(person)}>{t("شيل اسمي من الجهاز ده")}</button>}
            </div>
          )}
        </div>
      )}
    </SignInFrame>
  );
}

export default function LoginPage(props: LoginPageProps = {}) {
  const { en } = useErpText();
  const kept = useAuth((s) => s.tenant);
  const known = props.tenant || kept;
  // A shop's own server has one shop and its page is plain /login: it says which shop that is.
  const asks = IS_ON_PREMISE && !known && !props.tenantSlug;
  const here = useQuery({
    queryKey: ["onprem-shop"],
    queryFn: async () => {
      const { slug, workspace } = await api.get<{ slug?: string | null; workspace?: string | null }>("/onprem/status");
      const tenant = slug ? await api.get<TenantInfo>(`/tenants/resolve/${encodeURIComponent(slug)}`).catch(() => null) : null;
      return { tenant, workspace };
    },
    enabled: asks,
    retry: false,
  });
  if (asks && here.isPending) return <div className="min-h-screen bg-white" aria-busy="true" />;

  const tenant = known || here.data?.tenant;
  const slug = props.tenantSlug || HOST_WORKSPACE || tenant?.slug;
  // The business name in this page's language, then the other language, then the single stored name,
  // then the shop's record.
  const name = businessName(tenant?.login_config, tenant?.name ?? here.data?.workspace, !en) || (en ? "Mizan" : "ميزان");
  return <SignIn key={tenant?.id} tenant={tenant} slug={slug && slug !== "undefined" && slug !== "null" ? slug : undefined} name={name} onSuccess={props.onSuccess} />;
}
