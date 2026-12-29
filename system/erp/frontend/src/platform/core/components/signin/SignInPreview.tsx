// The sign-in page drawn small, as a picture: the real page at a computer's width, scaled to its box.
import { useLayoutEffect, useRef, useState } from "react";
import { useErpText } from "@app/lib/erpStrings";
import type { Look } from "./looks";
import type { Person } from "./people";
import { SignInFrame, type SignInShop } from "./SignInFrame";
import { ChooseName, DrawnForm } from "./SignInParts";

const WIDE = 1280;
const HIGH = 800;
const nothing = () => undefined;

export function SignInPreview({ look, shop, people }: { look: Look; shop: SignInShop; people: Person[] }) {
  const { en } = useErpText();
  const box = useRef<HTMLSpanElement>(null);
  const [scale, setScale] = useState(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setScale(el.clientWidth / WIDE);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, []);
  return (
    <span ref={box} aria-hidden inert className="relative block w-full overflow-hidden" style={{ aspectRatio: `${WIDE} / ${HIGH}` }}>
      <span dir="ltr" className="absolute left-0 top-0 block origin-top-left"
        style={{ width: WIDE, height: HIGH, transform: `scale(${scale})`, ["--si-h" as string]: `${HIGH}px` }}>
        <SignInFrame look={look} shop={shop} language={<span className="si-lang grid place-items-center">{en ? "العربية" : "English"}</span>}>
          {look === "people" && people.length
            ? <ChooseName people={people} greeting={shop.title || shop.subtitle} onPick={nothing} onOther={nothing} />
            : <DrawnForm />}
        </SignInFrame>
      </span>
    </span>
  );
}
