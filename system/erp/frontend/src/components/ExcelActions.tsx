// A list's Excel actions, the same on every page: buttons on a wide screen, in the «…» on a phone. The
// download is the list as the page shows it: `params` are the page's own search and filters. Its button says
// so while the file is being made, and can't be pressed again. A file that can't hold every line asks first (useDownload).
import { Download, FileSpreadsheet, type LucideIcon } from "lucide-react";
import { RowMenu } from "@/components/app/list";
import { Button } from "@/components/kit/button";
import { DropdownMenuGroup, DropdownMenuItem } from "@/components/kit/dropdown-menu";
import { Spinner } from "@/components/kit/spinner";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import { useDownload } from "@app/lib/useDownload";

const EXPORTS = {
  products: "/inventory/products/export", stock: "/inventory/stock/export", customers: "/contacts/customers/export",
  suppliers: "/purchases/suppliers/export", purchases: "/purchases/export", expenses: "/finance/expenses/export", sales: "/sales/export",
  activity: "/audit/activity/export",
};

export function ExcelActions({ list, params, onImport, more = [] }: {
  /** Without it: only the page's own actions (another tab is open). */
  list?: keyof typeof EXPORTS;
  params?: Record<string, string | string[] | undefined>;
  onImport?: () => void;
  /** The page's own lesser actions, beside these: on a phone they share the one «…». */
  more?: { icon: LucideIcon; label: string; run: () => void; phoneOnly?: boolean }[];
}) {
  const { en } = useErpText();
  const [making, download, asks] = useDownload();
  const actions: (NonNullable<typeof more>[number] & { busy?: string })[] = [
    ...(onImport ? [{ icon: FileSpreadsheet, label: en ? "Import from Excel" : "استيراد من Excel", run: onImport }] : []),
    ...(list ? [{ icon: Download, label: en ? "Download Excel" : "تنزيل Excel", run: () => void download(EXPORTS[list], params, `${list}.xlsx`), busy: making }] : []),
    ...more,
  ];
  return (
    <>
      {actions.filter((a) => !a.phoneOnly).map(({ icon: Icon, label, run, busy }) => (
        <Button key={label} variant="outline" size="lg" className={cn("max-md:hidden", busy && "disabled:opacity-100")} disabled={!!busy} onClick={run}>{busy ? <Spinner aria-hidden /> : <Icon />} {busy ?? label}</Button>
      ))}
      <div className="md:hidden">
        <RowMenu label={en ? "More" : "المزيد"} busy={making}>
          <DropdownMenuGroup>
            {actions.map(({ icon: Icon, label, run, busy }) => <DropdownMenuItem key={label} disabled={!!busy} onClick={run}><Icon /> {busy ?? label}</DropdownMenuItem>)}
          </DropdownMenuGroup>
        </RowMenu>
      </div>
      {asks}
    </>
  );
}
