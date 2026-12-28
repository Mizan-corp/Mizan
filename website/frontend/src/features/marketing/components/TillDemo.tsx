import { useState } from "react";
import {
  Barcode,
  Printer,
  RotateCcw,
  Check,
  Plus,
  Minus,
} from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import { sound } from "@/lib/sound";
import { useTranslation } from "@/i18n";

interface DemoItem {
  id: string;
  name: { ar: string; en: string };
  barcode: string;
  unitPrice: number;
}
type CartItem = DemoItem & { qty: number };

/** A made-up computer shop's products and prices: the section says so. */
const CATALOG_ITEMS: DemoItem[] = [
  { id: "item-1", name: { ar: "ماوس لاسلكي", en: "Wireless mouse" }, barcode: "2000000000023", unitPrice: 450 },
  { id: "item-2", name: { ar: "هارد SSD بسعة 480 جيجا", en: "480 GB SSD" }, barcode: "2000000000119", unitPrice: 1450 },
  { id: "item-3", name: { ar: "كابل HDMI بطول 2 متر", en: "HDMI cable, 2 m" }, barcode: "2000000000049", unitPrice: 280 },
  { id: "item-4", name: { ar: "فلاشة 64 جيجا", en: "64 GB USB drive" }, barcode: "2000000000126", unitPrice: 260 },
  { id: "item-5", name: { ar: "شاحن لابتوب 65 وات", en: "65 W laptop charger" }, barcode: "2000000000010", unitPrice: 1900 },
];

const INITIAL_CART: CartItem[] = [
  { ...CATALOG_ITEMS[0], qty: 2 },
  { ...CATALOG_ITEMS[1], qty: 1 },
  { ...CATALOG_ITEMS[2], qty: 1 },
];

interface PosDemoProps {
  compact?: boolean;
}

export function TillDemo({ compact = false }: PosDemoProps) {
  const { locale } = useTranslation();
  const isAr = locale === "ar";
  const lang = isAr ? "ar" : "en";
  const currency = isAr ? "ج.م" : "EGP";

  const [cart, setCart] = useState<CartItem[]>(INITIAL_CART);
  const [invoiceSeq, setInvoiceSeq] = useState<number>(1048);
  const [isFrozen, setIsFrozen] = useState<boolean>(false);
  const [isPrinted, setIsPrinted] = useState<boolean>(false);
  const [nextScanIndex, setNextScanIndex] = useState<number>(3); // starts pointing to item-4
  const [mobileTab, setMobileTab] = useState<"cart" | "receipt">("cart");

  const total = cart.reduce((sum, item) => sum + item.qty * item.unitPrice, 0);

  const fmt = (n: number) =>
    n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

  // Simulate Barcode Scan
  const handleScanBarcode = () => {
    if (isFrozen) return;

    const itemToScan = CATALOG_ITEMS[nextScanIndex % CATALOG_ITEMS.length];
    setNextScanIndex((prev) => prev + 1);

    setCart((prevCart) => {
      const existing = prevCart.find((it) => it.id === itemToScan.id);
      if (existing) {
        return prevCart.map((it) =>
          it.id === itemToScan.id ? { ...it, qty: it.qty + 1 } : it
        );
      }
      return [...prevCart, { ...itemToScan, qty: 1 }];
    });

    try {
      sound.scan();
    } catch {}
  };

  // Adjust item quantity
  const handleUpdateQty = (id: string, delta: number) => {
    if (isFrozen) return;
    setCart((prev) =>
      prev
        .map((item) => (item.id === id ? { ...item, qty: Math.max(1, item.qty + delta) } : item))
        .filter((item) => item.qty > 0)
    );
  };

  // Issue and Print Invoice
  const handleIssueInvoice = () => {
    if (isFrozen) return;
    setIsFrozen(true);
    setIsPrinted(true);
    setInvoiceSeq((prev) => prev + 1);
    setMobileTab("receipt");

    try {
      sound.success();
    } catch {}
  };

  // Reset Demo
  const handleReset = () => {
    setCart(INITIAL_CART);
    setIsFrozen(false);
    setIsPrinted(false);
    setNextScanIndex(3);
    setMobileTab("cart");
  };

  return (
    <div className="w-full rounded-lg border border-border bg-card shadow-xs overflow-hidden text-foreground">
      {/* Terminal Top Control Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 border-b border-border bg-muted/40 px-3.5 py-2">
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="font-mono text-xs border-border bg-background">
            <span className="flex h-1.5 w-1.5 rounded-full bg-success ms-1 inline-block" />
            {isAr ? "وردية مفتوحة" : "Shift open"}
          </Badge>
          <span className="text-xs text-muted-foreground font-mono">
            {isAr ? "فاتورة:" : "Invoice:"} <span className="num font-bold">INV-{invoiceSeq}</span>
          </span>
        </div>

        {/* Demo Action Buttons */}
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="outline"
            onClick={handleScanBarcode}
            disabled={isFrozen}
            className="text-xs h-8 px-2.5 gap-1 border-border"
          >
            <Barcode className="h-3.5 w-3.5 text-primary" />
            <span>{isAr ? "مسح باركود" : "Scan a barcode"}</span>
          </Button>

          <Button
            size="sm"
            onClick={handleIssueInvoice}
            disabled={isFrozen || cart.length === 0}
            className="text-xs h-8 px-3 bg-primary text-primary-foreground hover:bg-primary/90 font-medium gap-1"
          >
            <Printer className="h-3.5 w-3.5" />
            <span>{isAr ? "إصدار الفاتورة" : "Issue the invoice"}</span>
          </Button>

          <Button
            size="sm"
            variant="ghost"
            onClick={handleReset}
            className="text-xs h-8 px-2 text-muted-foreground hover:text-foreground"
            title={isAr ? "ابدأ من جديد" : "Start again"}
            aria-label={isAr ? "ابدأ من جديد" : "Start again"}
          >
            <RotateCcw className="h-3.5 w-3.5" />
          </Button>
        </div>
      </div>

      {/* Mobile Tab Switcher */}
      <div className="flex lg:hidden border-b border-border bg-muted/30 p-1 text-xs" role="tablist">
        <button
          role="tab"
          aria-selected={mobileTab === "cart"}
          onClick={() => setMobileTab("cart")}
          className={`flex-1 py-1.5 font-medium rounded-sm transition-colors ${
            mobileTab === "cart" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground"
          }`}
        >
          {isAr ? `الكاشير (${cart.length} أصناف)` : `Till (${cart.length} items)`}
        </button>
        <button
          role="tab"
          aria-selected={mobileTab === "receipt"}
          onClick={() => setMobileTab("receipt")}
          className={`flex-1 py-1.5 font-medium rounded-sm transition-colors ${
            mobileTab === "receipt" ? "bg-background text-foreground shadow-xs" : "text-muted-foreground"
          }`}
        >
          {isAr ? "الإيصال" : "Receipt"} {isPrinted && <Check className="inline h-3.5 w-3.5 ms-1 text-success" />}
        </button>
      </div>

      {/* Grid: POS Cart Lines vs Receipt */}
      <div className={`grid grid-cols-1 ${compact ? "lg:grid-cols-1" : "lg:grid-cols-12"} divide-y lg:divide-y-0 lg:divide-x lg:divide-x-reverse divide-border`}>
        {/* Left: Cart Table / Item List */}
        <div className={`${mobileTab === "cart" ? "block" : "hidden"} lg:block ${compact ? "p-4 space-y-3" : "lg:col-span-7 p-4 sm:p-5 space-y-3"}`}>
          <div className="flex items-center justify-between text-xs font-semibold text-muted-foreground border-b border-border pb-2">
            <span>{isAr ? "الصنف" : "Item"}</span>
            <span>{isAr ? "الكمية والسعر" : "Quantity and price"}</span>
          </div>

          <div className="space-y-2 max-h-[320px] overflow-y-auto pe-1">
            {cart.map((item) => (
              <div
                key={item.id}
                className="flex items-center justify-between gap-3 rounded-md border border-border/80 bg-background p-2.5 text-xs transition-colors"
              >
                <div className="flex flex-col min-w-0">
                  <span className="font-semibold text-foreground truncate">{item.name[lang]}</span>
                  <span className="text-muted-foreground font-mono text-xs">
                    <span className="num">{item.barcode}</span>
                  </span>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {!compact && !isFrozen && (
                    <div className="flex items-center gap-1 border border-border rounded-md px-1 py-0.5 bg-muted/30">
                      <button
                        onClick={() => handleUpdateQty(item.id, -1)}
                        className="p-1 hover:text-foreground text-muted-foreground transition-colors"
                        aria-label={isAr ? "إنقاص الكمية" : "One less"}
                      >
                        <Minus className="h-3 w-3" />
                      </button>
                      <span className="num px-1.5 font-bold font-mono text-xs text-foreground">
                        {item.qty}
                      </span>
                      <button
                        onClick={() => handleUpdateQty(item.id, 1)}
                        className="p-1 hover:text-foreground text-muted-foreground transition-colors"
                        aria-label={isAr ? "زيادة الكمية" : "One more"}
                      >
                        <Plus className="h-3 w-3" />
                      </button>
                    </div>
                  )}

                  {compact && (
                    <span className="text-xs text-muted-foreground">
                      {isAr ? "الكمية:" : "Qty:"} <span className="num font-bold font-mono">{item.qty}</span>
                    </span>
                  )}

                  <div className="text-end min-w-[70px]">
                    <div className="num font-bold text-foreground">
                      {fmt(item.qty * item.unitPrice)}
                    </div>
                    <div className="text-muted-foreground text-xs">{currency}</div>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Cart Live Totals */}
          <div className="border-t border-border pt-3 space-y-1.5 text-xs">
            <div className="flex justify-between items-baseline font-bold text-sm">
              <span className="text-foreground">{isAr ? "الإجمالي:" : "Total:"}</span>
              <span className="text-primary font-mono text-base">
                <span className="num font-bold">{fmt(total)}</span> <span className="text-xs">{currency}</span>
              </span>
            </div>
          </div>
        </div>

        {/* Right: Receipt Preview */}
        <div className={`${mobileTab === "receipt" ? "block" : "hidden"} lg:block ${compact ? "p-4 bg-muted/20" : "lg:col-span-5 p-4 sm:p-5 bg-muted/20 space-y-3"}`}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-semibold text-muted-foreground">
              {isAr ? "الإيصال" : "Receipt"}
            </span>
            {isPrinted ? (
              <Badge variant="outline" className="border-success/40 text-success bg-success/10 text-xs">
                <Check className="h-3 w-3 ms-1 inline" /> {isAr ? "صدرت الفاتورة" : "Invoice issued"}
              </Badge>
            ) : (
              <Badge variant="outline" className="text-muted-foreground text-xs">
                {isAr ? "لم تصدر بعد" : "Not issued yet"}
              </Badge>
            )}
          </div>

          {/* Receipt Canvas */}
          <div className="receipt-paper rounded-md p-4 text-xs font-mono space-y-2.5">
            <div className="text-center space-y-0.5 border-b border-dashed border-border pb-2.5">
              <div className="font-bold text-foreground text-sm">
                {isAr ? "محل تجريبي" : "Sample shop"}
              </div>
              <div className="text-muted-foreground text-xs">
                {isAr ? "إيصال رقم:" : "Receipt no.:"} <span className="num font-bold text-foreground">INV-{invoiceSeq}</span>
              </div>
            </div>

            {/* Receipt Table Rows */}
            <div className="space-y-1.5 py-1 text-xs">
              {cart.map((line) => (
                <div key={line.id} className="flex justify-between items-baseline gap-2">
                  <div className="truncate text-foreground max-w-[140px]">
                    {line.name[lang]}
                  </div>
                  <div className="text-end shrink-0 text-muted-foreground">
                    <span className="num">{line.qty}</span> × <span className="num">{fmt(line.unitPrice)}</span> ={" "}
                    <span className="num font-semibold text-foreground">{fmt(line.qty * line.unitPrice)}</span>
                  </div>
                </div>
              ))}
            </div>

            {/* Receipt Math */}
            <div className="border-t border-dashed border-border pt-2 space-y-1 text-xs">
              <div className="flex justify-between font-bold text-sm text-foreground">
                <span>{isAr ? "الإجمالي:" : "Total:"}</span>
                <span>
                  <span className="num">{fmt(total)}</span> {currency}
                </span>
              </div>
            </div>

            <div className="text-center pt-2 text-muted-foreground text-xs border-t border-dashed border-border">
              {isAr ? "نموذج للتجربة" : "A demo, not a real receipt"}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
