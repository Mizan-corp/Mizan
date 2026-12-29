// The sign-in page's three looks, around whatever is being asked (a name, a password). The settings
// draw the same component, small.
import { useLayoutEffect, useRef, type CSSProperties, type ReactNode } from "react";
import { WorkspaceMark } from "@/components/WorkspaceMark";
import { useErpText } from "@app/lib/erpStrings";
import type { Colours, Look } from "./looks";
import "./signIn.css";
import "./signInStrings";

export interface SignInShop {
  name: string;
  logo?: string | null;
  cover?: string | null;
  title?: string | null;
  subtitle?: string | null;
  support?: string | null;
  /** «يعمل على ميزان» at the foot. */
  credited: boolean;
  colours: Colours;
}

/** The shop's name as large as its place allows: whole words, and three lines at most. */
function BigName({ name }: { name: string }) {
  const box = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const fit = () => {
      const wide = el.clientWidth;
      if (!wide) return;
      const stacked = getComputedStyle(el).getPropertyValue("--stacked").trim() === "1";
      let [low, high] = stacked ? [24, 62] : [32, 152];
      const fits = (size: number) => {
        el.style.fontSize = `${size}px`;
        return el.scrollWidth <= wide && el.scrollHeight <= size * 1.2 * 3 + 2 && el.scrollHeight <= (stacked ? 190 : 470);
      };
      el.style.overflowWrap = "normal";
      if (!fits(high)) {
        while (high - low > 1) {
          const mid = Math.floor((low + high) / 2);
          if (fits(mid)) low = mid;
          else high = mid;
        }
        // One word longer than the page even at the smallest size is the only thing cut in two.
        if (!fits(low)) el.style.overflowWrap = "anywhere";
      }
    };
    fit();
    void document.fonts?.ready.then(fit);
    if (typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(fit);
    seen.observe(el.parentElement!);
    return () => seen.disconnect();
  }, [name]);
  return <h1 ref={box} className="si-big" dir="auto">{name}</h1>;
}

const FOLDS = [
  ["up", "M-120 1000 260-160 660 330 330 1000z"], ["down", "M260-160 860 1000 660 330z"],
  ["down", "M1460-160 860 1000 1060 330z"], ["up", "M1840 1000 1460-160 1060 330 1390 1000z"],
];

export function SignInFrame({ look, shop, language, help, children }: {
  look: Look;
  shop: SignInShop;
  /** The language button. */
  language: ReactNode;
  /** What else stands under the form (a shop's own server: its certificate). */
  help?: ReactNode;
  children: ReactNode;
}) {
  const { t, locale } = useErpText();
  const { colours } = shop;
  const mark = <WorkspaceMark name={shop.name} logoUrl={shop.logo} size="lg" className="si-mark" />;
  const hello = (shop.title || shop.subtitle) && (
    <div className="si-hello" dir="auto">
      {shop.title && <p className="si-title">{shop.title}</p>}
      {shop.subtitle && <p>{shop.subtitle}</p>}
    </div>
  );
  const foot = (shop.support || help || shop.credited) && (
    <footer className="si-foot">
      {shop.support && <p className="si-support" dir="auto">{shop.support}</p>}
      {help}
      {shop.credited && <p>{t("يعمل على ميزان")}</p>}
    </footer>
  );
  const vars = {
    "--si-button": colours.button, "--si-on-button": colours.onButton, "--si-link": colours.link, "--si-behind": colours.behind,
  } as CSSProperties;

  return (
    <div className="si" dir={locale === "en" ? "ltr" : "rtl"} style={vars}>
      {look === "people" && (
        <div className="si-page si-names">
          <header>{mark}<b dir="auto">{shop.name}</b>{language}</header>
          <main>{children}{foot}</main>
        </div>
      )}
      {look === "big_name" && (
        <div className="si-page si-name">
          <header>{mark}{language}</header>
          <BigName name={shop.name} />
          <main>{hello}{children}</main>
          {foot}
        </div>
      )}
      {look === "card" && (
        <div className="si-page si-card">
          {shop.cover
            ? <img className="si-cover" src={shop.cover} alt="" onError={(e) => { e.currentTarget.hidden = true; }} />
            : <svg className="si-cover" viewBox="0 0 1440 900" preserveAspectRatio="xMidYMid slice" aria-hidden>{FOLDS.map(([way, d]) => <path key={d} className={`si-fold-${way}`} d={d} />)}</svg>}
          <main className="si-paper">
            <div className="si-top">{mark}<h1 dir="auto">{shop.name}</h1>{language}</div>
            {hello}{children}{foot}
          </main>
        </div>
      )}
    </div>
  );
}
