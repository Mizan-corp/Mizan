// What the sign-in page asks: which name, and the username and password.
import { useId, useState, type FormEvent, type ReactNode, type Ref } from "react";
import { Plus } from "lucide-react";
import { Spinner } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import type { Person } from "./people";
import "./signInStrings";

export function Face({ person }: { person: Person }) {
  return <span className="si-face" style={{ background: person.colour }} aria-hidden>{[...person.name][0]}</span>;
}

function Names({ people, onPick, onOther }: { people: Person[]; onPick: (p: Person) => void; onOther: () => void }) {
  const { t, named } = useErpText();
  // Two people of one name are told apart by what they sign in with.
  const same = (p: Person) => people.some((o) => o !== p && o.name === p.name);
  return (
    <ul className="si-who">
      {people.map((p) => (
        <li key={p.username}>
          <button type="button" onClick={() => onPick(p)}>
            <Face person={p} />
            <span className="si-words">
              <b dir="auto">{p.name}</b>
              <span dir="auto">{same(p) || !p.role ? p.username : named(p.role, p.role_en)}</span>
            </span>
          </button>
        </li>
      ))}
      <li>
        <button type="button" className="si-else" data-signin-other onClick={onOther}>
          <span className="si-face" aria-hidden><Plus /></span>
          <span className="si-words"><b>{t("حد تاني")}</b><span>{t("باسم المستخدم")}</span></span>
        </button>
      </li>
    </ul>
  );
}

/** The look's first step: whose name it is. `said` is a refusal, `note` anything else worth saying. */
export function ChooseName({ people, greeting, said, note, heading, onPick, onOther }: {
  people: Person[];
  greeting?: string | null;
  said?: ReactNode;
  note?: ReactNode;
  heading?: Ref<HTMLHeadingElement>;
  onPick: (p: Person) => void;
  onOther: () => void;
}) {
  const { t } = useErpText();
  return (
    <>
      <h1 ref={heading} tabIndex={-1}>{t("اختار اسمك")}</h1>
      {greeting && <p className="si-hello" dir="auto">{greeting}</p>}
      {said ? <p role="alert" className="si-error">{said}</p> : note && <p role="status" className="si-notice">{note}</p>}
      <Names people={people} onPick={onPick} onOther={onOther} />
    </>
  );
}

/** The username and password as a picture: no real boxes, so a browser can't fill the owner's own in. */
export function DrawnForm() {
  const { t } = useErpText();
  return (
    <div className="si-form">
      <div className="si-field"><b className="si-label">{t("اسم المستخدم أو الإيميل")}</b><div className="si-box" /></div>
      <div className="si-field"><b className="si-label">{t("كلمة السر")}</b><div className="si-box" /></div>
      <div className="si-go">{t("دخول")}</div>
    </div>
  );
}

export function SignInForm({ person, username, password, busy, error, notice, onUsername, onPassword, onSubmit }: {
  /** Whose password is asked for; without one the username is asked for too. */
  person?: Person;
  username: string;
  password: string;
  busy?: boolean;
  error?: ReactNode;
  notice?: ReactNode;
  onUsername: (v: string) => void;
  onPassword: (v: string) => void;
  onSubmit: () => void;
}) {
  const { t } = useErpText();
  const id = useId();
  const [shown, setShown] = useState(false);
  const submit = (e: FormEvent) => { e.preventDefault(); if (!busy) onSubmit(); };
  return (
    <form className="si-form" onSubmit={submit} aria-busy={busy || undefined}>
      {notice && !error && <p role="status" className="si-notice">{notice}</p>}
      {error && <p role="alert" id={`${id}-error`} className="si-error">{error}</p>}
      {person ? (
        // A password manager pairs the password with this; read-only, so it can't put someone else here.
        <input className="sr-only" type="text" name="username" autoComplete="username" value={person.username} readOnly tabIndex={-1} aria-hidden />
      ) : (
        <div className="si-field">
          <label htmlFor={`${id}-user`}>{t("اسم المستخدم أو الإيميل")}</label>
          <div className="si-box">
            <input id={`${id}-user`} type="text" name="username" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false}
              required autoFocus={!username} value={username} onChange={(e) => onUsername(e.target.value)} />
          </div>
        </div>
      )}
      <div className="si-field">
        <label htmlFor={`${id}-pass`}>{t("كلمة السر")}</label>
        <div className="si-box">
          <input id={`${id}-pass`} key={person?.username} type={shown ? "text" : "password"} name="password" autoComplete="current-password"
            required autoFocus={!!person || !!username} aria-describedby={error ? `${id}-error` : undefined}
            value={password} onChange={(e) => onPassword(e.target.value)} />
          <button type="button" aria-pressed={shown} aria-label={shown ? t("إخفاء كلمة السر") : t("إظهار كلمة السر")} onClick={() => setShown(!shown)}>{shown ? t("إخفاء") : t("إظهار")}</button>
        </div>
      </div>
      <button type="submit" className="si-go" disabled={busy}>{busy ? <Spinner className="size-5" /> : t("دخول")}</button>
    </form>
  );
}
