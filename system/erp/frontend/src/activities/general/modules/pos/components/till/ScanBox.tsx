import { ScanBarcode } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Kbd } from "@/components/kit/kbd";
import { ErrorBox, Spinner } from "@/components/ui";
import { qty as fq } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useErpText } from "@app/lib/erpStrings";
import { DrugInfo } from "@activities/pharmacy/variants/pos";
import type { Product, Till } from "../../hooks/useTill";
import { leftText } from "./left";
import { hasPrice, listedPrice, splitScan } from "../../lib";
import { Amount } from "../Amount";
import { isNumberBox } from "../Keypad";
import { MoreProducts } from "../NoProducts";
import { ServicesButton } from "../ServicesPick";
import { TILL_WORDS } from "../../tillStrings";

const SHOWN = 8;

/** What the box's text finds, and which of it Enter takes. */
export function useFinder(till: Till) {
  const { search, asked, products, barcodeRef, pick, offered, entered, setEntered, keys, dialogOpen, paying, cart } = till;
  const [hi, setHi] = useState(0);
  const [moved, setMoved] = useState(false);
  const last = useRef<{ items: Product[]; total: number }>({ items: [], total: 0 });
  if (products.data) last.current = products.data;

  const onlyTimes = /^[^*]+\*\s*$/.test(search);
  const hits = last.current.items.slice(0, SHOWN), more = last.current.total > hits.length;
  const fresh = asked === search.trim() && !!products.data && !products.isFetching;

  useEffect(() => { setHi(0); setMoved(false); }, [search]);
  const on = search.trim() && !onlyTimes && fresh ? hits[hi] : undefined;
  useEffect(() => { offered.current = on ? { product: on, moved } : null; });
  useEffect(() => {
    if (entered === null || (entered === search && !fresh && !products.isError)) return;
    setEntered(null);
    if (entered !== search) return;
    if (on) pick(on); else sound.error();
  });
  // The cursor waits here, wherever a dialog or a button took it; but an amount being typed is typed to its end.
  useEffect(() => { if (keys && !dialogOpen && !paying && !(cart.length && isNumberBox(document.activeElement))) barcodeRef.current?.focus(); }, [keys, dialogOpen, paying, cart.length, barcodeRef]);

  const move = (by: 1 | -1) => { setMoved(true); setHi((h) => Math.max(0, Math.min(hits.length - 1, h + by))); };
  return { hits, more, hi, fresh, onlyTimes, move };
}
type Finder = ReturnType<typeof useFinder>;

/** `up`: the list is above the box, its nearest product the first. `narrow`: a button beside it leaves room for a short hint only. */
export function ScanInput({ finder, till, up = false, narrow = false, className }: { finder: Finder; till: Till; up?: boolean; narrow?: boolean; className: string }) {
  const { t } = useErpText();
  const { search, setSearch, barcodeRef, cart } = till;
  return (
    <input
      ref={barcodeRef} role="combobox" aria-expanded={!!search.trim()} aria-controls="till-found" autoComplete="off" spellCheck={false} value={search}
      aria-label={t("امسح أو ابحث")} placeholder={t(narrow ? "اكتب اسم الصنف" : "امسح الباركود أو اكتب اسم الصنف")} onChange={(e) => setSearch(e.target.value)}
      className={`min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-base placeholder:text-muted-foreground ${className}`}
      onKeyDown={(e) => {
        // What is in the box is the reader's to take (lib/barcodeReader); an empty box moves on to the money.
        if (e.key === "Enter") { e.preventDefault(); if (!search.trim() && cart.length) document.getElementById("pay-received")?.focus(); }
        else if (search && (e.key === "ArrowDown" || e.key === "ArrowUp")) { e.preventDefault(); finder.move((e.key === "ArrowDown") !== up ? 1 : -1); }
        else if (search && e.key === "Escape") { e.stopPropagation(); setSearch(""); }
      }}
    />
  );
}

export function Hits({ finder, till, up = false, className }: { finder: Finder; till: Till; up?: boolean; className: string }) {
  const { t, tf } = useErpText();
  const { search, products, pick } = till;
  const { hits, more, hi, fresh, onlyTimes } = finder;
  const box = useRef<HTMLDivElement>(null), first = hits[0]?.id;
  useEffect(() => { box.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" }); }, [hi, first, hits.length]);
  const list = hits.map((p, i) => <Found key={p.id} p={p} till={till} on={i === hi} onPick={() => pick(p)} />);
  return (
    <div ref={box} id="till-found" role="listbox" aria-label={t("الأصناف")} className={className}>
      {!search.trim() ? null
        : onlyTimes ? <p className="p-5 text-muted-foreground">{tf("الكمية {n}. امسح الصنف أو اكتب اسمه.", { n: search.trim().slice(0, -1) })}</p>
          : products.isError ? <div className="p-3"><ErrorBox message={(products.error as Error).message} onRetry={() => products.refetch()} /></div>
            : !hits.length ? <p className="grid min-h-16 place-items-center p-5 text-muted-foreground">{fresh ? tf("مفيش صنف فيه «{text}».", { text: splitScan(search).code }) : <Spinner />}</p>
              : <>{more && up && <MoreProducts className="p-3" />}{up ? list.reverse() : list}{more && !up && <MoreProducts className="p-3" />}</>}
    </div>
  );
}

/** Where goods come from: a scan or a code goes straight to the sale; a name opens a list to pick from. */
export function ScanBox({ till }: { till: Till }) {
  const finder = useFinder(till);
  return (
    <div className="relative flex h-17 flex-none items-center gap-3 border-b-2 border-foreground px-4 text-muted-foreground focus-within:border-primary focus-within:text-primary">
      <ScanBarcode className="size-6.5 shrink-0" aria-hidden />
      <ScanInput finder={finder} till={till} className="h-16 text-xl" />
      <Kbd>F1</Kbd>
      <ServicesButton till={till} className="h-11 rounded-xl border border-line bg-card px-4 font-semibold text-foreground hover:border-primary/60" />
      {!!till.search.trim() && <Hits finder={finder} till={till} className="absolute inset-x-[-1px] top-full z-20 max-h-[60vh] overflow-y-auto rounded-b-2xl border border-line bg-card text-foreground shadow-xl" />}
    </div>
  );
}

function Found({ p, till, on, onPick }: { p: Product; till: Till; on: boolean; onPick: () => void }) {
  const words = useErpText(TILL_WORDS), { t, tf } = words;
  const has = till.cart.find((x) => x.product.id === p.id)?.qty;
  const gone = p.current_qty != null && Number(p.current_qty) <= 0;
  return (
    <button type="button" role="option" aria-selected={on} onClick={onPick}
      className={`flex min-h-14 w-full items-center gap-4 border-b border-line px-5 py-2 text-start last:border-b-0 hover:bg-primary/8 ${on ? "bg-primary/8" : ""}`}>
      <span className="min-w-0 flex-1">
        <b className={`block font-semibold ${gone ? "text-muted-foreground" : ""}`}><bdi>{p.name}</bdi></b>
        {till.pharmacy && <DrugInfo product={p} compact />}
        <span className="flex gap-3.5 text-[13px] text-muted-foreground">
          {p.current_qty != null && <span className={gone ? "font-semibold text-destructive-ink" : ""}>{leftText(p, words, "found")}</span>}
          {has && <span className="font-semibold text-primary">{tf("في الفاتورة {n}", { n: fq(has) })}</span>}
        </span>
      </span>
      {hasPrice(p, till.mode) ? <span className="flex items-baseline gap-1.5">{p.price_from && <span className="text-sm text-muted-foreground">{t("تبدأ من")}</span>}<Amount v={listedPrice(p, till.mode)} className={`text-lg ${gone ? "text-muted-foreground" : ""}`} /></span>
        : <span className="text-sm font-semibold text-warning-ink">{t("من غير سعر")}</span>}
    </button>
  );
}
