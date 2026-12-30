// The goods of a transfer or a request as they are being chosen: scan or type, and each product is one line.
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Plus, ScanBarcode, X } from "lucide-react";
import { Input } from "@/components/kit/input";
import { useToast } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { latinDigits } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useDebounced } from "@/lib/useDebounced";
import { cn } from "@/lib/utils";
import { TwoReadings } from "@app/components/TwoReadings";
import { asCode, useBarcodeReader } from "@app/lib/barcodeReader";
import { readQuantity, readsTwoWays, stepped, unread } from "@app/lib/quantity";
import { unbroken } from "@app/lib/unbroken";
import { PAD, Panel, ROW } from "../stocktake/parts";
import { looksLikeBarcode } from "../stocktake/tally";
import { FIELD, HALF, halved, QTY } from "./parts";
import { useWords } from "./words";

export interface Product { id: string; name: string; name_en: string | null; unit: string; code?: string | null; barcode?: string | null; kind?: string | null }
export interface Item { product: Product; qty: string }
export const amount = (i: Item) => readQuantity(i.qty, i.product.unit);

/** What is chosen, and the products the typed words find. `paused`: a box over the page takes the keys. */
export function useGoods(start: Item[], paused = false) {
  const { t, tf, name, apart } = useWords();
  const { toast } = useToast();
  const [items, setItems] = useState(start);
  const now = useRef(items);
  now.current = items;
  const [find, setFind] = useState("");
  const box = useRef<HTMLInputElement>(null), last = useRef<HTMLInputElement>(null), typing = useRef(false);
  const text = useDebounced(find.trim(), 250);
  const found = useQuery({
    queryKey: ["products", "to-send", text], enabled: text.length > 1,
    queryFn: () => api.get<{ items: Product[] }>("/products", { search: asCode(text), page: 1, page_size: 8 }).then((r) => r.items.filter((p) => p.kind !== "service")),
  });
  const hits = text.length > 1 && find.trim() ? (found.data ?? []).filter((p) => !items.some((i) => i.product.id === p.id)).slice(0, 5) : [];
  const none = text.length > 1 && !!find.trim() && found.data?.length === 0 && !looksLikeBarcode(find);
  useEffect(() => { if (typing.current) { typing.current = false; last.current?.focus(); last.current?.select(); } }, [items]);

  // Two scans can answer together: what is there already is read from the list as it is then.
  const add = (product: Product, scanned = false) => {
    if (!scanned) typing.current = true;
    setItems((all) => (all.some((i) => i.product.id === product.id)
      ? all.map((i) => (i.product.id === product.id ? { ...i, qty: stepped(i.qty, i.product.unit, 1) } : i)) : [...all, { product, qty: "1" }]));
    setFind("");
  };
  const scan = async (raw: string) => {
    const code = asCode(raw);
    if (!code) return;
    const known = items.find((i) => i.product.barcode === code)?.product;
    try {
      const product = known ?? await api.get<Product>(`/products/barcode/${encodeURIComponent(code)}`);
      if (product.kind === "service") { sound.error(); toast("error", t("ده خدمة، ومالهاش مخزون.")); return; }
      const line = now.current.find((i) => i.product.id === product.id);
      if (line && unread(line.qty, line.product.unit)) {
        sound.error();
        setFind("");
        toast("error", tf("ما اتزودش. اكتب كمية «{name}» الأول.", { name: apart(name(line.product)) }));
        return;
      }
      sound.scan();
      add(known ?? { ...product, barcode: code }, true);
    } catch (e) {
      sound.error();
      setFind("");
      toast("error", e instanceof ApiError && e.status === 404 ? t("مفيش صنف بالباركود ده.") : (e as Error).message);
    }
  };
  useBarcodeReader((code) => void scan(code), { box, enabled: !paused });
  const entered = (e: KeyboardEvent) => {
    if (e.key !== "Enter" || e.defaultPrevented) return;
    e.preventDefault();
    if (looksLikeBarcode(find)) void scan(find); else if (hits.length === 1) add(hits[0]);
  };
  return { items, setItems, hits, none, find, setFind, add, entered, box, last, ready: (free?: (id: string) => string | undefined) => items.length > 0 && items.every((i) => amount(i)?.gt(0) && !wrong(i, free?.(i.product.id))) };
}

/** What stops a quantity by itself, whatever the branch has. */
const wrong = (i: Item, free?: string): "none" | "half" | null => (readsTwoWays(i.qty, i.product.unit) ? null : !amount(i)?.gt(0) ? "none" : halved(amount(i), i.product.unit, free) ? "half" : null);

/** `have`: the small line under a product; `free`: how many there are of it; `under`: what a line says is wrong with it. */
export function Goods({ of, title, have, free, bad, under }: {
  of: ReturnType<typeof useGoods>; title: string; have?: (p: Product, i?: Item) => ReactNode; free?: (id: string) => string | undefined; bad?: (i: Item) => boolean; under?: (i: Item, set: (qty: string) => void) => ReactNode;
}) {
  const { t, tf, items: count, name, apart, lang } = useWords();
  const { items, setItems, hits } = of;
  const set = (id: string, qty: string) => setItems((all) => all.map((i) => (i.product.id === id ? { ...i, qty } : i)));
  return (
    <Panel title={title} side={items.length > 0 && count(items.length)}>
      <div className={PAD}>
        <div className="relative">
          <ScanBarcode className="pointer-events-none absolute inset-y-0 start-3 my-auto size-5 text-muted-foreground" aria-hidden />
          <Input ref={of.box} className={cn(FIELD, "ps-11")} autoComplete="off" value={of.find} onChange={(e) => of.setFind(e.target.value)} onKeyDown={of.entered} placeholder={t("امسح الباركود أو اكتب الاسم")} aria-label={t("امسح الباركود أو اكتب الاسم")} />
        </div>
        {hits.length > 0 && <ul className="mt-1.5 overflow-hidden rounded-lg border border-input">{hits.map((p) => (
          <li key={p.id} className={ROW}><button type="button" onClick={() => of.add(p)} className="flex min-h-14 w-full items-center gap-3 px-3 py-2 text-start hover:bg-background">
            <span className="min-w-0 flex-1"><b className="block font-medium [overflow-wrap:anywhere]" lang={lang(name(p))}>{unbroken(name(p))}</b>{have && <small className="block text-[13px] text-muted-foreground">{have(p)}</small>}</span><Plus className="size-5 shrink-0" aria-hidden />
          </button></li>
        ))}</ul>}
        {of.none && <p className="pt-2 text-[14px] text-muted-foreground">{t("مفيش صنف بالاسم ده.")}</p>}
      </div>
      {items.length > 0 && <ul className="border-t border-line">{items.map((i, at) => { const slip = wrong(i, free?.(i.product.id)); return (
        <li key={i.product.id} className={cn(ROW, "px-4 py-3 md:px-5")}>
          <div className="flex items-center gap-2">
            <span className="min-w-0 flex-1"><b className="block font-semibold leading-snug [overflow-wrap:anywhere]" lang={lang(name(i.product))}>{unbroken(name(i.product))}</b>{have && <small className="block text-[13px] text-muted-foreground">{have(i.product, i)}</small>}</span>
            <Input ref={at === items.length - 1 ? of.last : undefined} data-cart-number className={QTY} dir="ltr" inputMode="decimal" autoComplete="off" value={i.qty} aria-invalid={!!slip || bad?.(i) || undefined} aria-label={`${t("الكمية")}: ${name(i.product)}`} onChange={(e) => set(i.product.id, latinDigits(e.target.value))} />
            <button type="button" aria-label={`${t("شيل")}: ${name(i.product)}`} onClick={() => setItems((all) => all.filter((x) => x.product.id !== i.product.id))} className="-me-2 grid size-11 shrink-0 place-items-center rounded-lg hover:bg-background"><X className="size-[18px]" aria-hidden /></button>
          </div>
          {readsTwoWays(i.qty, i.product.unit) && <TwoReadings typed={i.qty} unit={i.product.unit} onPick={(qty) => set(i.product.id, qty)} className="mt-2" />}
          {slip && <p className="mt-1 text-[14px] text-destructive-ink">{slip === "none" ? t("اكتب كمية أكبر من صفر، أو شيل الصنف.") : unbroken(tf(HALF, { name: apart(name(i.product)) }))}</p>}
          {!slip && under?.(i, (qty) => set(i.product.id, qty))}
        </li>
      ); })}</ul>}
    </Panel>
  );
}
