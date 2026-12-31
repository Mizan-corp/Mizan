// The top bar's branch. On the home and the sales list it starts with «كل فروعي»; elsewhere it is the one branch the work is in.
import { useState } from "react";
import { useLocation } from "react-router-dom";
import { Building2, ChevronDown, Search } from "lucide-react";
import { Button } from "@/components/kit/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from "@/components/kit/dropdown-menu";
import { sound } from "@/lib/sound";
import { cn } from "@/lib/utils";
import { countForm, type CountForms } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { useBranch } from "./AppShell";
import { showBranches, useBranchView } from "./branchView";

/** The pages that can show every branch at once. */
const WIDE = ["/", "/sales"];
const ALL = "all";
/** From this many up, a search box, and the list scrolls. */
const MANY = 9;
const BRANCHES: CountForms = ["فرع واحد", "فرعين", "{n} فروع", "{n} فرع"];

const bare = (path: string) => path.replace(/\/+$/, "");
const plain = (s: string) => s.toLowerCase().replace(/[أإآ]/g, "ا").replace(/ة/g, "ه").replace(/ى/g, "ي").trim();

export function BranchMenu() {
  const { t, tf } = useErpText();
  const { warehouses, branchId, branchName, setBranchId } = useBranch();
  const view = useBranchView();
  const { pathname } = useLocation();
  const { tenantTo } = useTenantNav();
  const [typed, setTyped] = useState("");
  const [open, setOpen] = useState(false);
  const wide = view.several && WIDE.some((p) => bare(tenantTo(p)) === bare(pathname));
  const all = wide && view.all;
  const name = all ? view.name : branchName;
  const look = "h-8 min-w-0 shrink gap-1.5 px-2.5 font-medium border-border bg-white max-lg:h-11";
  const label = (
    <>
      <Building2 className="size-3.5 text-primary max-sm:hidden" data-icon="inline-start" />
      <span className="truncate text-xs font-semibold sm:max-w-32">{name}</span>
    </>
  );
  if (warehouses.length < 2) return <span className={cn("inline-flex items-center rounded-md border", look)}>{label}</span>;

  const many = warehouses.length >= MANY;
  const found = typed.trim() ? warehouses.filter((b) => plain(b.name).includes(plain(typed))) : warehouses;
  const choose = (id: string) => {
    sound.click();
    if (id === ALL) showBranches("all");
    else {
      setBranchId(id);
      if (wide) showBranches("one");
    }
    setOpen(false);
  };
  return (
    <DropdownMenu open={open} onOpenChange={(now) => { setOpen(now); setTyped(""); }}>
      <DropdownMenuTrigger render={<Button variant="outline" size="sm" className={cn(look, "hover:bg-muted/50")} />}>
        {label}
        <ChevronDown className="size-3 opacity-50" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className={many ? "w-72 max-w-[calc(100vw-2rem)]" : "w-56"}>
        {many && (
          <div className="relative p-1">
            <Search aria-hidden className="pointer-events-none absolute start-3.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
            <input
              type="search" aria-label={t("دوّر على فرع")} placeholder={t("دوّر على فرع")} value={typed} onChange={(e) => setTyped(e.target.value)}
              // The menu picks an item by its first letters: what is typed here is for the search.
              onKeyDown={(e) => {
                if (e.key === "Enter" && typed.trim() && found.length) { e.preventDefault(); choose(found[0].id); }
                if (!["Escape", "ArrowDown", "ArrowUp", "Tab"].includes(e.key)) e.stopPropagation();
              }}
              className="h-9 w-full rounded-md border border-input bg-card ps-9 pe-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 max-lg:h-11"
            />
          </div>
        )}
        <DropdownMenuGroup>
          {!many && <DropdownMenuLabel>{t("الفروع والمخازن")}</DropdownMenuLabel>}
          <DropdownMenuRadioGroup value={all ? ALL : branchId ?? ""} onValueChange={(v) => choose(String(v))}>
            {wide && !typed.trim() && (
              <DropdownMenuRadioItem value={ALL} className="mb-1 border-b border-border/60 font-semibold max-lg:min-h-11">
                {t("كل فروعي")} <span className="text-xs font-normal text-muted-foreground">{tf(BRANCHES[countForm(warehouses.length)], { n: warehouses.length })}</span>
              </DropdownMenuRadioItem>
            )}
            {/* The last row fades, so it is plain that there are more. */}
            <div className={cn(many && "max-h-80 overflow-y-auto overscroll-contain", many && found.length >= MANY && "pb-6 [mask-image:linear-gradient(to_bottom,#000_calc(100%-2.5rem),transparent)]")}>
              {found.map((b) => <DropdownMenuRadioItem key={b.id} value={b.id} className="max-lg:min-h-11">{b.name}</DropdownMenuRadioItem>)}
            </div>
          </DropdownMenuRadioGroup>
          {!found.length && <p className="m-0 px-3 py-4 text-center text-sm text-muted-foreground">{t("مفيش فرع بالاسم ده")}</p>}
        </DropdownMenuGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
