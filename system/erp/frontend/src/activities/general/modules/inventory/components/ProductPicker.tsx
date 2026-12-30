// Find a product by name, code or barcode (the server searches; at most 8 shown) and pick it. `find`: another list to
// search than the products' own, for who may not read that one; `key` names it.
import { useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { Input, Spinner } from "@/components/ui";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import type { Paged, ProductRow } from "../api";

addErpStrings({
  "ابحث عن صنف بالاسم أو الكود أو الباركود…": "Search by name, code or barcode…",
  "بحث عن صنف": "Find a product",
  "لا يوجد صنف يطابق «{q}»": "No product matches “{q}”",
});

type Pickable = Pick<ProductRow, "id" | "name" | "name_en" | "code"> & Partial<Pick<ProductRow, "barcode" | "cost_price">>;

export function ProductPicker<T extends Pickable = ProductRow>({ id, onPick, placeholder = "ابحث عن صنف بالاسم أو الكود أو الباركود…", exclude = [], showCost = false, find, aside }: {
  id?: string; onPick: (p: NoInfer<T>) => void; placeholder?: string; exclude?: string[]; showCost?: boolean;
  find?: { key: string; run: (q: string) => Promise<T[]> }; aside?: (p: NoInfer<T>) => ReactNode;
}) {
  const { t, tf, named, lang } = useErpText();
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    const wait = setTimeout(() => setQ(typed.trim()), 250);
    return () => clearTimeout(wait);
  }, [typed]);
  const found = useQuery({
    queryKey: ["product-picker", find?.key ?? "", q],
    queryFn: () => (find ? find.run(q) : api.get<Paged<T>>("/products", { search: q, page: 1, page_size: 8 }).then((page) => page.items)),
    enabled: q.length > 1,
  });
  const rows = (found.data ?? []).filter((p) => !exclude.includes(p.id));
  return (
    <div>
      <div className="relative">
        <Search className="pointer-events-none absolute start-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" aria-hidden />
        <Input id={id} className="ps-9 pointer-coarse:h-11" placeholder={t(placeholder)} value={typed} onChange={(e) => setTyped(e.target.value)}
               aria-label={t("بحث عن صنف")} autoComplete="off" />
      </div>
      {q.length > 1 && (
        <div className="mt-1 grid gap-0.5 rounded-lg border border-line bg-card p-1 shadow-sm">
          {found.isLoading ? (
            <div className="grid place-items-center p-2"><Spinner /></div>
          ) : found.isError ? (
            <p className="p-2 text-xs text-destructive">{(found.error as Error).message}</p>
          ) : !rows.length ? (
            <p className="p-2 text-xs text-muted">{tf("لا يوجد صنف يطابق «{q}»", { q })}</p>
          ) : rows.map((p) => (
            <button key={p.id} type="button"
                    className="flex items-center justify-between gap-3 rounded-md px-2 py-1.5 text-start text-sm hover:bg-elevated pointer-coarse:min-h-11"
                    onClick={() => { onPick(p); setTyped(""); setQ(""); }}>
              <span className="min-w-0 truncate font-semibold" lang={lang(named(p.name, p.name_en))}>{named(p.name, p.name_en)}</span>
              <span className="num shrink-0 text-xs text-muted" dir="ltr">
                {p.code ?? p.barcode ?? ""}{showCost && Number(p.cost_price) > 0 ? ` · ${money(p.cost_price)}` : ""}
              </span>
              {aside?.(p)}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
