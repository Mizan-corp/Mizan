/**
 * The tax authority's code of each product, and of each unit (ETA slice R2). A category's code stands in
 * for its products that have none of their own; a product's own is used once it is ready.
 * /eta/codes, reached from the set-up (/eta); 404 where that is off.
 */
import { useState, type ReactNode } from "react";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileSpreadsheet } from "lucide-react";
import { Button, Card, Empty, ErrorBox, Input, Select } from "@/components/ui";
import { Skeleton } from "@/components/kit/skeleton";
import { Switch } from "@/components/kit/switch";
import { useTranslation } from "@/i18n";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { ImportDialog } from "@app/components/import/ImportDialog";
import { dataLang, erpNamed } from "@app/lib/erpStrings";
import { TenantLink } from "@app/lib/tenant";
import { CODES_KEY, PRODUCTS_KEY, SETUP_KEY, useEtaChange } from "../components/etaForm";

type Lang = "ar" | "en";
type Show = "without" | "waiting" | "own" | "all";
interface Codes {
  products: Record<"all" | "own" | "category" | "waiting" | "without" | "barcodes", number>;
  categories: { id: string; name: string; name_en: string | null; code: string | null; products: number; without: number }[];
  delivery: { code: string | null; needed: boolean };
  units: { unit: string; products: number; code: string | null }[];
  unit_choices: { code: string; ar: string; en: string }[];
}
interface Product { id: string; name: string; name_en: string | null; barcode: string | null; code: string | null; approved: boolean | null; uses: string | null }
interface Page { total: number; page: number; size: number; items: Product[] }

const GPC = "https://gpc-browser.gs1.org/";
const items = (n: number) => n === 0 ? "مفيش أصناف" : n === 1 ? "صنف واحد" : n === 2 ? "صنفين" : n >= 3 && n <= 10 ? `${n} أصناف` : `${n} صنف`;

const S = {
  ar: {
    title: "أكواد الأصناف", back: "رجوع لخطوات الإيصال الإلكتروني", error: "تعذر تحميل الأكواد.", missing: "الصفحة دي مش موجودة",
    intro: "كل سطر في الإيصال الإلكتروني لازم يكون عليه كود معروف لمصلحة الضرائب. ينفع واحد من التلاتة دول:",
    kinds: ["باركود المصنع (13 رقم). مش محتاج موافقة.", "كود سجلته باسمك وأوله EG-\u200e. محتاج موافقة المصلحة، ودليلها بيقول خلال 15 يوم.",
      "كود مجموعة الصنف (8 أرقام أولها 1000). المصلحة بتقبله لحد ما أكوادك تتوافق عليها."],
    find: "دوّر على كود المجموعة في موقع GS1", findHint: "بالإنجليزي. الكود اللي محتاجه اسمه Brick.",
    without: (n: number, all: number) => all === 0 ? "لسه مفيش أصناف عندك" : n === 0 ? "كل الأصناف ليها كود" : `${items(n)} من ${all} لسه من غير كود`,
    categories: "التصنيفات", categoriesHint: "كود التصنيف بيتستخدم لأصنافه اللي مالهاش كود خاص بيها. لو أصناف التصنيف من أنواع مختلفة، اكتب كود كل صنف لوحده.", noCategories: "مفيش تصنيفات عندك.", noneLacks: "مفيش تصنيف فيه أصناف من غير كود.", allCategories: (n: number) => `كل التصنيفات (${n})`,
    products: "الأصناف", count: items, codeOf: (x: string) => `كود ${x}`, saveOf: (x: string) => `حفظ كود ${x}`, save: "حفظ", saving: "بيتحفظ…",
    show: { without: "من غير كود", waiting: "مستنية موافقة", own: "ليها كود خاص", all: "الكل" } as Record<Show, string>,
    search: "ابحث في الأصناف", none: "مفيش أصناف هنا.", approved: "المصلحة وافقت عليه", uses: (c: string, waits: boolean) => `بيستخدم كود التصنيف${waits ? " لحد ما المصلحة توافق" : ""}: ${c}`, barcode: "الباركود",
    prev: "الصفحة السابقة", next: "الصفحة التالية", page: (p: number, all: number) => `صفحة ${p} من ${all}`,
    barcodes: (n: number) => `استخدم باركود المصنع ${n > 2 ? "لـ " : "ل"}${items(n)}`, barcodesHint: "أصناف من غير كود وعليها باركود مصنع مكتوب صح. لو المصلحة مش عارفة باركود منهم هترفض الإيصال اللي هو فيه، فراجعهم بعدها.",
    excel: "الأكواد في Excel", excelHint: "القالب فيه أصنافك بأكوادها، واللي من غير كود الأول (لحد 5,000 صنف).",
    units: "الوحدات", unitsHint: "الوحدة اللي بتبيع بيها، واسمها عند المصلحة.", unitOf: (u: string) => `الوحدة: ${u}`, pick: "اختار الوحدة",
    delivery: "التوصيل", deliveryHint: "رسوم التوصيل بتتكتب سطر لوحده في الإيصال، فمحتاجة كود.",
  },
  en: {
    title: "Item codes", back: "Back to the e-receipt steps", error: "Couldn't load the codes.", missing: "This page doesn't exist",
    intro: "Every line of an e-receipt needs a code the tax authority knows. Any one of these works:",
    kinds: ["The factory barcode (13 digits). It needs no approval.", "A code you registered, starting with EG-. The tax authority has to approve it; its guide says within 15 days.",
      "The code of the product's group (8 digits starting with 1000). The tax authority takes it until your own codes are approved."],
    find: "Find a group's code on the GS1 site", findHint: "The code you need is called a Brick.",
    without: (n: number, all: number) => all === 0 ? "You have no products yet" : n === 0 ? "Every product has a code" : `${n} of ${all} products have no code yet`,
    categories: "Categories", categoriesHint: "A category's code is used for its products with no code of their own. If the category holds different kinds of products, write each product's code instead.", noCategories: "You have no categories.", noneLacks: "No category has products without a code.", allCategories: (n: number) => `All categories (${n})`,
    products: "Products", count: (n: number) => n === 0 ? "No products" : `${n} ${n === 1 ? "product" : "products"}`, codeOf: (x: string) => `Code of ${x}`, saveOf: (x: string) => `Save the code of ${x}`, save: "Save", saving: "Saving…",
    show: { without: "No code", waiting: "Waiting for approval", own: "Own code", all: "All" } as Record<Show, string>,
    search: "Search the products", none: "No products here.", approved: "The tax authority approved it", uses: (c: string, waits: boolean) => `Uses its category's code${waits ? " until the tax authority approves its own" : ""}: ${c}`, barcode: "Barcode",
    prev: "Previous page", next: "Next page", page: (p: number, all: number) => `Page ${p} of ${all}`,
    barcodes: (n: number) => `Use the factory barcode of ${n} ${n === 1 ? "product" : "products"}`, barcodesHint: "Products with no code whose factory barcode is written correctly. If the tax authority doesn't know one of them, it refuses the receipt it is on, so check them afterwards.",
    excel: "Codes in Excel", excelHint: "The template holds your products with their codes, those with no code first (up to 5,000 products).",
    units: "Units", unitsHint: "The unit you sell in, and its name at the tax authority.", unitOf: (u: string) => `Unit: ${u}`, pick: "Pick the unit",
    delivery: "Delivery", deliveryHint: "A delivery fee is a line of its own on the receipt, so it needs a code.",
  },
};
type Words = typeof S.en;

function Part({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <Card className="p-5 sm:p-6">
      <section aria-label={title} className="grid grid-cols-1 gap-4">
        <div>
          <h2 className="m-0 text-base font-semibold text-foreground">{title}</h2>
          {hint && <p className="m-0 mt-1 text-sm text-muted-foreground">{hint}</p>}
        </div>
        {children}
      </section>
    </Card>
  );
}

/** One thing's code: typed, then saved by itself. */
function CodeRow({ name, about, path, code, approved, s, lang }:
  { name: string; about?: ReactNode; path: string; code: string | null; approved?: boolean | null; s: Words; lang: Lang }) {
  const asks = approved !== undefined;
  const [typed, setTyped] = useState<string | null>(null);
  const [said, setSaid] = useState<boolean | null>(null);
  const { run, busy, problem, reset } = useEtaChange<Codes>(CODES_KEY, lang, [PRODUCTS_KEY, SETUP_KEY]);
  const value = typed ?? code ?? "";
  const own = asks && /^\s*eg-/i.test(value);
  const ok = said ?? approved ?? false;
  const dirty = value.trim() !== (code ?? "") || (own && ok !== (approved ?? false));
  const save = () => run({ method: "put", path, body: asks ? { code: value.trim(), approved: own && ok } : { code: value.trim() } },
    { onSuccess: () => { setTyped(null); setSaid(null); } });
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <form className="flex flex-wrap items-center gap-x-4 gap-y-2" onSubmit={(e) => { e.preventDefault(); if (dirty) save(); }}>
        <div className="min-w-0 flex-1 basis-48">
          <p className="m-0 text-sm font-semibold text-foreground"><bdi lang={dataLang(lang, name)}>{name}</bdi></p>
          {about && <p className="m-0 mt-0.5 text-xs text-muted-foreground">{about}</p>}
        </div>
        <div className="flex min-w-0 flex-1 basis-64 items-center gap-2 sm:flex-none">
          <Input aria-label={s.codeOf(name)} dir="ltr" maxLength={120} spellCheck={false} autoComplete="off" className="sm:w-56" value={value} onChange={(e) => { setTyped(e.target.value); reset(); }} />
          {dirty && <Button type="submit" size="sm" disabled={busy} aria-label={s.saveOf(name)}>{busy ? s.saving : s.save}</Button>}
        </div>
        {own && (
          <label className="flex basis-full items-center gap-2 text-xs text-foreground sm:justify-end">
            <Switch checked={ok} onCheckedChange={setSaid} aria-label={s.approved} /><span aria-hidden>{s.approved}</span>
          </label>
        )}
        {problem && <div className="basis-full">{problem}</div>}
      </form>
    </li>
  );
}

const LIST = "m-0 list-none divide-y divide-border p-0";

function Products({ data, s, lang }: { data: Codes; s: Words; lang: Lang }) {
  const qc = useQueryClient();
  const n = data.products;
  const [show, setShow] = useState<Show>(n.without === 0 && n.all > 0 ? "all" : "without");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [excel, setExcel] = useState(false);
  const take = useEtaChange<Codes>(CODES_KEY, lang, [PRODUCTS_KEY, SETUP_KEY]);
  const q = useQuery({
    queryKey: [...PRODUCTS_KEY, show, search, page], placeholderData: keepPreviousData,
    queryFn: () => api.get<Page>(`/eta/codes/products?show=${show}&q=${encodeURIComponent(search)}&page=${page}`),
  });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.size)) : 1;
  return (
    <Part title={s.products}>
      {n.barcodes > 0 && (
        <div className="grid grid-cols-1 justify-items-start gap-2 rounded-lg bg-muted/50 p-4">
          <p className="m-0 text-sm text-foreground">{s.barcodesHint}</p>
          <Button type="button" variant="outline" className="h-auto! min-h-9 max-w-full py-1.5 whitespace-normal!" disabled={take.busy} onClick={() => take.run({ method: "post", path: "codes/barcodes" })}>{s.barcodes(n.barcodes)}</Button>
          {take.problem}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="button" variant="outline" onClick={() => setExcel(true)}><FileSpreadsheet className="size-4" />{s.excel}</Button>
        <p className="m-0 min-w-0 flex-1 basis-56 text-xs text-muted-foreground">{s.excelHint}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {(["without", "waiting", "own", "all"] as const).map((k) => (
          <button key={k} type="button" aria-pressed={show === k} onClick={() => { setShow(k); setPage(1); }}
            className={`min-h-9 rounded-full border px-3 text-xs font-medium outline-none focus-visible:ring-[3px] focus-visible:ring-ring/30 ${show === k ? "border-primary bg-primary text-primary-foreground" : "border-border bg-card text-foreground hover:bg-accent"}`}>
            {s.show[k]} ({n[k]})
          </button>
        ))}
      </div>
      <Input type="search" aria-label={s.search} placeholder={s.search} value={search} maxLength={100} onChange={(e) => { setSearch(e.target.value); setPage(1); }} />
      {q.isPending ? <Skeleton className="h-40 w-full" /> : q.isError ? <ErrorBox message={s.error} onRetry={() => q.refetch()} />
        : q.data.items.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{s.none}</p> : (
          <ul className={LIST}>
            {q.data.items.map((p) => (
              <CodeRow key={p.id} name={erpNamed(lang, p.name, p.name_en)} path={`codes/products/${p.id}`} code={p.code} approved={p.approved} s={s} lang={lang}
                about={p.uses && p.uses !== p.code ? s.uses(p.uses, !!p.code) : p.barcode ? <>{s.barcode} <bdi>{p.barcode}</bdi></> : undefined} />
            ))}
          </ul>
        )}
      {pages > 1 && (
        <div className="flex items-center justify-between gap-3">
          <Button type="button" variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>{s.prev}</Button>
          <span className="text-xs text-muted-foreground">{s.page(page, pages)}</span>
          <Button type="button" variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>{s.next}</Button>
        </div>
      )}
      <ImportDialog open={excel} onClose={() => setExcel(false)} path="/eta/codes/import" entity="eta-codes" noun={["أكواد الأصناف", "Item codes"]}
        onImported={() => { for (const k of [CODES_KEY, PRODUCTS_KEY, SETUP_KEY]) void qc.invalidateQueries({ queryKey: k }); }} />
    </Part>
  );
}

function Units({ data, s, lang }: { data: Codes; s: Words; lang: Lang }) {
  const { run, busy, problem } = useEtaChange<Codes>(CODES_KEY, lang, [SETUP_KEY]);
  return (
    <Part title={s.units} hint={s.unitsHint}>
      <ul className={LIST}>
        {data.units.map((u) => (
          <li key={u.unit} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3 first:pt-0 last:pb-0">
            <div className="min-w-0 flex-1 basis-40">
              <p className="m-0 text-sm font-semibold text-foreground"><bdi lang={dataLang(lang, u.unit)}>{u.unit}</bdi></p>
              <p className="m-0 mt-0.5 text-xs text-muted-foreground">{s.count(u.products)}</p>
            </div>
            <Select aria-label={s.unitOf(u.unit)} className="basis-56 sm:w-56" disabled={busy} value={u.code ?? ""} onChange={(e) => run({ method: "put", path: "units", body: { unit: u.unit, code: e.target.value } })}>
              {!u.code && <option value="">{s.pick}</option>}
              {data.unit_choices.map((c) => <option key={c.code} value={c.code}>{c[lang]} ({c.code})</option>)}
            </Select>
          </li>
        ))}
      </ul>
      {problem}
    </Part>
  );
}

/** Those with products a code is missing for; one given its code here stays, to be looked at again. The rest on request. */
function Categories({ data, s, lang }: { data: Codes; s: Words; lang: Lang }) {
  const [asked] = useState(() => new Set(data.categories.filter((c) => c.without > 0).map((c) => c.id)));
  const [all, setAll] = useState(false);
  const shown = data.categories.filter((c) => all || c.without > 0 || asked.has(c.id));
  return (
    <Part title={s.categories} hint={s.categoriesHint}>
      {data.categories.length === 0 ? <p className="m-0 text-sm text-muted-foreground">{s.noCategories}</p>
        : shown.length === 0 && <p className="m-0 text-sm text-muted-foreground">{s.noneLacks}</p>}
      {shown.length > 0 && (
        <ul className={LIST}>
          {shown.map((c) => <CodeRow key={c.id} name={erpNamed(lang, c.name, c.name_en)} about={s.count(c.products)} path={`codes/categories/${c.id}`} code={c.code} s={s} lang={lang} />)}
        </ul>
      )}
      {shown.length < data.categories.length && (
        <Button type="button" variant="outline" className="justify-self-start" onClick={() => setAll(true)}>{s.allCategories(data.categories.length)}</Button>
      )}
    </Part>
  );
}

export default function EtaCodesPage() {
  const { locale } = useTranslation();
  const lang: Lang = locale === "en" ? "en" : "ar";
  const s = S[lang];
  const q = useQuery({ queryKey: CODES_KEY, queryFn: () => api.get<Codes>("/eta/codes"), retry: (n, e) => n < 2 && isUnreachable(e) });

  if (q.isPending) return <div className="mx-auto max-w-4xl space-y-4 p-4" aria-busy="true"><Skeleton className="h-10 w-48" /><Skeleton className="h-64 w-full" /></div>;
  if (q.isError) return <div className="mx-auto max-w-4xl p-4">{q.error instanceof ApiError && q.error.status === 404 ? <Empty text={s.missing} /> : <ErrorBox message={s.error} onRetry={() => q.refetch()} />}</div>;
  const data = q.data;

  return (
    <div className="mx-auto max-w-4xl space-y-5 p-4">
      <header>
        <TenantLink to="/eta" className="text-sm font-semibold text-primary underline underline-offset-4">{s.back}</TenantLink>
        <h1 className="m-0 mt-3 text-2xl font-bold text-foreground">{s.title}</h1>
        <p className="m-0 mt-1 text-sm text-muted-foreground">{s.intro}</p>
        <ul className="m-0 mt-2 list-disc space-y-1 ps-5 text-sm text-foreground">{s.kinds.map((k) => <li key={k}>{k}</li>)}</ul>
        <p className="m-0 mt-2 text-sm text-muted-foreground">
          <a href={GPC} target="_blank" rel="noreferrer" className="font-semibold text-primary underline underline-offset-4">{s.find}</a>. {s.findHint}
        </p>
        <p role="status" className="m-0 mt-3 text-sm font-semibold text-foreground">{s.without(data.products.without, data.products.all)}</p>
      </header>

      <Categories data={data} s={s} lang={lang} />
      {data.units.length > 0 && <Units data={data} s={s} lang={lang} />}
      {(data.delivery.needed || data.delivery.code) && (
        <Part title={s.delivery} hint={s.deliveryHint}>
          <ul className={LIST}><CodeRow name={s.delivery} path="codes/delivery" code={data.delivery.code} s={s} lang={lang} /></ul>
        </Part>
      )}
      <Products data={data} s={s} lang={lang} />
    </div>
  );
}
