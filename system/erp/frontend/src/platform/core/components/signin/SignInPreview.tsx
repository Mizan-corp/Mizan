// The sign-in page drawn small, as a picture: the real page at a computer's width (or `wide`), scaled to its box.
import { useLayoutEffect, useRef, useState } from "react";
import { useErpText } from "@app/lib/erpStrings";
import type { Look } from "./looks";
import type { Person } from "./people";
import { SignInFrame, type SignInShop } from "./SignInFrame";
import { ChooseName, DrawnForm } from "./SignInParts";

const nothing = () => undefined;

export function SignInPreview({ look, shop, people, wide = 1280, high = 800 }: { look: Look; shop: SignInShop; people: Person[]; wide?: number; high?: number }) {
  const { en } = useErpText();
  const box = useRef<HTMLSpanElement>(null);
  const [scale, setScale] = useState(0);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setScale(el.clientWidth / wide);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, [wide]);
  return (
    <span ref={box} aria-hidden inert className="relative block w-full overflow-hidden" style={{ aspectRatio: `${wide} / ${high}` }}>
      <span dir="ltr" className="absolute left-0 top-0 block origin-top-left"
        style={{ width: wide, height: high, transform: `scale(${scale})`, ["--si-h" as string]: `${high}px` }}>
        <SignInFrame look={look} shop={shop} language={<span className="si-lang grid place-items-center">{en ? "العربية" : "English"}</span>}>
          {look === "people" && people.length
            ? <ChooseName people={people} greeting={shop.title || shop.subtitle} onPick={nothing} onOther={nothing} />
            : <DrawnForm />}
        </SignInFrame>
      </span>
    </span>
  );
}
