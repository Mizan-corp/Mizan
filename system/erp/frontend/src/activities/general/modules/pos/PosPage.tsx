/**
 * PAGE CONTRACT
 * Page: نقطة البيع (/pos)
 * User: كاشير يخدم عميلًا أماميًا تحت ضغط الوقت
 * Outcome: إتمام بيع (نقدي/آجل/مقسّم) بسرعة ميكانيكية فائقة أو تعليق الفاتورة
 * Primary information: باركود/بحث المنتجات، إيصال الفاتورة الحالية (.receipt-paper)، الإجمالي، حالة الوردية
 * Hardware Velocity: F1 بحث · F2 كاش · F3 آجل · F4 تعليق/استئناف · F8 جملة/تجزئة · F9 مسح · Esc إغلاق
 * Tactile Feedback: نقرات صوتية اصطناعية لكل مسح باركود وإضافة وزيادة ونقصان وإتمام
 * Settings (module centre, POS-9): require_active_shift (لا بيع بلا وردية؛ وإلا فالنقدي وحده يحتاجها)،
 *   allow_price_override (تعديل سعر السطر لمن يملك sales:override_price)، auto_print_receipt (طباعة بعد البيع)،
 *   enable_quick_numpad (لوحة الأرقام في نافذة الدفع).
 */
import Decimal from "decimal.js";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Banknote,
  CalendarClock,
  Check,
  Minus,
  Package,
  Pause,
  Play,
  Plus,
  Printer,
  ScanBarcode,
  ShoppingCart,
  Trash2,
  TriangleAlert,
  X,
  Keyboard,
  Building2,
} from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { api, ApiError, apiUrl, isUnreachable } from "@/lib/api";
import { printDocument, printReceipt, receiptParams, receiptPath } from "@app/lib/documents";
import { D, formatTime, money, moneyEGP, qty as fq, writeWhen } from "@/lib/format";
import { Button, ConfirmDialog, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { Stagger, StaggerItem } from "@/components/motion";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/kit/input-group";
import { Kbd } from "@/components/kit/kbd";
import { ACCESS_KEY, useAccess } from "@app/lib/access";
import { useBarcodeReader } from "@app/lib/barcodeReader";
import { checkConnection, isReachable, noteConnection, REMEMBERED, remembered, useConnection } from "@app/lib/connection";
import { inCredit } from "@app/lib/customerBalance";
import { useErpText } from "@app/lib/erpStrings";
import { stockWords } from "@app/lib/unitWords";
import { type NewSale, newLocalId, NotKept } from "@app/lib/offline";
import {
  checkDeviceKeeps, checkout as recordAtTill, LOCAL_SHIFT, savePendingShift, sendWaiting, shiftHere, told, useSaleQueue,
} from "@app/lib/saleSync";
import { useHasKeys } from "@/lib/keyboard";
import { sound } from "@/lib/sound";
import { useBranch } from "@app/components/AppShell";
import { useAfterScans } from "./hooks/useAfterScans";
import { useOpeningCash } from "./hooks/useOpeningCash";
import { usePayment } from "./hooks/usePayment";
import { ThermalReceiptSettingsModal } from "./components/ThermalReceiptSettingsModal";
import { DiscountControl, discountControlId, WHOLE_SALE } from "./components/DiscountControl";
import { MissedCodes, type MissedCode } from "./components/MissedCodes";
import { NoBranch } from "./components/NoBranch";
import { SellingEnded } from "./components/SellingEnded";
import { AccountBalance } from "./components/AccountBalance";
import { NoProducts } from "./components/NoProducts";
import { PriceField } from "./components/PriceField";
import { PriceNow } from "./components/PriceNow";
import { QuantityField, quantityFieldId } from "./components/QuantityField";
import { ConnectionNotice, SavedSalesChips, SavedSalesDialog } from "./components/SavedSales";
import { OpeningCashSource } from "./components/OpeningCashSource";
import { Under, wrong } from "./components/Under";
import { UnfinishedSale } from "./components/UnfinishedSale";
import { useOpenCart } from "./openCart";
import { PosKeyboardShortcutsModal } from "./components/PosKeyboardShortcutsModal";
import { DrugInfo, PrescriptionPanel, prescriptionNeeds } from "@activities/pharmacy/variants/pos";
import { useWorkspaceProfile, variantOf } from "@app/lib/workspace";
import { documentTaxes, sumTaxes, useVat, type TaxCode } from "@app/lib/vat";
import { useAuth } from "@/stores/auth";
import { useDiscountLimit, usePosSettings } from "./api";
import { availableQty, keptCatalogue, offerFor, refusal, scanKept, searchKept, syncCatalogue, tillTime } from "./offlineTill";
import { useNoPrice } from "./noPrice";
import "./posStrings";
import {
  canOverridePrice, type Discount, discountOf, hasPrice, itemCount, lineAmount, linePrice, listedPrice, overLimit, paymentGate, priceChanged, readQty, soldInFractions, splitScan, stepQty, tooMuch,
} from "./lib";
import { readMoney, UNREAD } from "./money";

interface Warehouse { id: string; name: string }
interface Product {
  id: string; name: string; barcode: string | null; code: string | null; unit: string;
  retail_price: string; wholesale_price: string; image_url: string | null;
  /** VAT code (ADR-014 D6); the rates come from /settings/vat. */
  tax_code?: TaxCode;
  /** What the branch can sell (from /products with warehouse_id); undefined when not known. */
  current_qty?: string | number | null;
  /** What the branch has beside that and can't sell. */
  expired_qty?: string | number | null; held_qty?: string | number | null;
  /** Values of the activity's product fields (a drug's scientific name, prescription flags…). */
  extra?: Record<string, unknown>;
}
interface Customer { id: string; name: string; balance: string; credit_limit: string | null }
interface Wallet { id: string; name: string; type: string }
/** `price`: another price than the product's, typed by a user allowed to (POS setting
 * allow_price_override and sales:override_price); the server checks the same. */
/** `qty`: exact, as text (up to three decimals). */
interface CartItem { product: Product; qty: string; discount?: Discount | null; price?: string }
interface SaleResult { id: string; invoice_number: string; status?: string; extra?: Record<string, unknown> }
/** The cart as it was paid: kept with the sale, to come back if the server refuses it after a reload. */
interface Bill {
  cart: CartItem[]; mode: "retail" | "wholesale"; discount: Discount | null; isCredit: boolean; customerId: string; rx: Record<string, string>;
}
interface HeldBill { id: string; cart: CartItem[]; discount?: Discount | null; mode: "retail" | "wholesale"; rx?: Record<string, string>; at: string }

const SALE_TIMEOUT_MS = 12_000;

const HELD_KEY = "mizan.held_bills";

const LEGACY_HELD_KEY = "vendora.held_bills";

function buildSaleBody(args: {
  warehouseId: string; shiftId: string | null; mode: "retail" | "wholesale";
  customerId: string; cart: CartItem[]; payment: ReturnType<typeof usePayment>["request"];
  extra?: Record<string, string>; localId: string; overridePrice: boolean; wholeDiscount: Decimal; soldAt?: string;
}) {
  return {
    warehouse_id: args.warehouseId,
    shift_id: args.shiftId,
    sale_mode: args.mode,
    customer_id: args.customerId || null,
    items: args.cart.map((i) => ({
      product_id: i.product.id,
      qty: i.qty,
      unit_price: linePrice(i, args.mode, args.overridePrice).toString(),
      discount: discountOf(i.discount, lineAmount(i, args.mode, args.overridePrice)).toFixed(2),
    })),
    discount_amount: args.wholeDiscount.toFixed(2),
    ...args.payment,
    // The sale's own fields (a pharmacy's prescription), only those filled in.
    extra: Object.fromEntries(Object.entries(args.extra ?? {}).filter(([, v]) => v?.trim())),
    // The device's id for this sale, the same on every retry and in the offline queue: the
    // server records it once (SAL-2).
    local_id: args.localId,
    created_at: args.soldAt,
  };
}

export default function PosPage() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  // What the grid shows: once the typing rests, not at each key of a scan.
  const [asked, setAsked] = useState("");
  useEffect(() => {
    const rest = setTimeout(() => setAsked(search.trim()), 200);
    return () => clearTimeout(rest);
  }, [search]);
  const [missed, setMissed] = useState<MissedCode[]>([]);
  const [cart, setCart] = useState<CartItem[]>([]);
  useEffect(() => { if (!cart.length) setMissed([]); }, [cart.length]);
  const [mode, setMode] = useState<"retail" | "wholesale">("retail");
  // The discount on the whole sale, after the lines' own.
  const [saleDiscount, setSaleDiscount] = useState<Discount | null>(null);
  const maxDiscount = useDiscountLimit();
  const discounts = D(maxDiscount).gt(0);
  const [payOpen, setPayOpen] = useState(false);
  const [customerId, setCustomerId] = useState("");
  const [saleDone, setSaleDone] = useState<SaleResult | null>(null);
  // The last completed sale, for F7 (reprint) after its dialog is closed (#60).
  const [lastSale, setLastSale] = useState<SaleResult | null>(null);
  // The cart line that + / - / Delete act on: the last one scanned unless the cashier picks another (#60).
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [held, setHeld] = useState<HeldBill[]>(() => {
    try {
      const bills = JSON.parse(localStorage.getItem(HELD_KEY) ?? localStorage.getItem(LEGACY_HELD_KEY) ?? "[]") as HeldBill[];
      return bills.map((b) => ({ ...b, cart: b.cart.map((i) => ({ ...i, qty: String(i.qty), discount: i.discount?.kind ? i.discount : null })) })); // held as numbers before
    } catch { return []; }
  });
  const [resumeOpen, setResumeOpen] = useState(false);
  const [openShiftFor, setOpenShiftFor] = useState<Warehouse | null>(null);
  const { amount: initialAmount, setAmount: setInitialAmount, left: leftInDrawer } = useOpeningCash("pos-opening", openShiftFor?.id);
  const barcodeRef = useRef<HTMLInputElement>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const { toast } = useToast();
  const { t, tf, en } = useErpText();
  const can = useAuth((s) => s.can);
  const userId = useAuth((s) => s.user?.id);
  const reachable = useConnection((s) => s.reachable);
  const keys = useHasKeys();
  const saved = useSaleQueue();
  const [savedSale, setSavedSale] = useState<{ total: string; change: string } | null>(null);
  useEffect(() => { void checkDeviceKeeps(); }, []);
  const settings = usePosSettings();
  const override = canOverridePrice(settings, can);
  // The line whose price is being typed (price override).
  const [pricing, setPricing] = useState<string | null>(null);
  // A product nobody has priced, whose price is being written before it goes in the cart.
  const [priceNow, setPriceNow] = useState<{ product: Product; qty: string; available?: string | null } | null>(null);
  const noPrice = useNoPrice();
  // The activity's POS variant (ADR-006 phase 4): a pharmacy shows drug details and asks for the
  // prescription when the cart needs one.
  const profile = useWorkspaceProfile();
  const pharmacy = variantOf(profile.data, "pos") === "pharmacy";
  const [rx, setRx] = useState<Record<string, string>>({});

  const { branchId, branchName, noBranch, warehouses, branchError, reloadBranches } = useBranch();
  const warehouseId = branchId ?? "";

  const customers = useQuery({ queryKey: ["pos-customers"], queryFn: () => remembered<Customer[]>("/customers"), enabled: payOpen, ...REMEMBERED });
  const wallets = useQuery({ queryKey: ["pos-wallets"], queryFn: () => remembered<Wallet[]>("/wallets"), enabled: payOpen, ...REMEMBERED });

  // What the till needs to go on without a connection, kept fresh while there is one.
  const kept = useQuery({
    queryKey: ["till-kept", warehouseId],
    queryFn: async () => {
      const catalogue = isReachable() ? await syncCatalogue(warehouseId) : await keptCatalogue(warehouseId);
      // The shifts screen's code too: it is a tap away, and can't be fetched later.
      if (isReachable()) void Promise.allSettled([remembered("/customers"), remembered("/wallets"), import("./screens/ShiftsPage")]);
      return { at: catalogue?.at };
    },
    enabled: !!warehouseId,
    refetchInterval: 5 * 60_000,
    retry: false,
    ...REMEMBERED,
  });

  const shift = useQuery({
    queryKey: ["shift", "current", warehouseId],
    queryFn: () => shiftHere(warehouseId),
    enabled: !!warehouseId,
    retry: false,
    ...REMEMBERED,
  });

  /** Asks the server; when it can't be reached, answers from the products kept on this device. */
  async function orFromDevice<T>(ask: () => Promise<T>, device: (c: NonNullable<Awaited<ReturnType<typeof keptCatalogue>>>) => T): Promise<T> {
    if (isReachable()) {
      try {
        return await ask();
      } catch (e) {
        if (!isUnreachable(e)) throw e;
        noteConnection(false);
      }
    }
    const catalogue = await keptCatalogue(warehouseId);
    if (!catalogue) throw new ApiError(0, t("لا يوجد اتصال، ولم تُحفظ أصناف هذا الفرع على الجهاز بعد. تُحفظ أول مرة تفتح فيها نقطة البيع وأنت متصل."));
    return device(catalogue);
  }

  const products = useQuery({
    queryKey: ["pos-products", asked, warehouseId, reachable ? "server" : saved.waiting.length],
    queryFn: () => orFromDevice(
      () => api.get<{ items: Product[] }>("/products", {
        search: asked || undefined,
        warehouse_id: warehouseId || undefined,
        for_sale: "true",
        page: 1,
        page_size: 40,
        is_active: "true",
      }, { timeoutMs: 8000 }),
      (c) => ({ items: searchKept(c, asked).map((p) => ({ ...p, current_qty: availableQty(p, warehouseId, saved.mine)?.toString() ?? null })) }),
    ),
    enabled: !!warehouseId,
    ...REMEMBERED,
  });

  const customer = customers.data?.find((c) => c.id === customerId) ?? null;
  const shiftMissing = shift.data === null;
  // Whether a sale can be paid now, and in cash: cash always needs the user's open shift here;
  // with require_active_shift on (the default) every sale does (the server's rule, SAL-3).
  const gate = paymentGate(shift.isSuccess ? !!shift.data : undefined, settings.requireActiveShift);
  // The trial or the plan ended: no sale is started. A shift still opens for sales this device has to send.
  const ended = !!useAccess()?.ended;
  const canOpenShift = can("shifts") && (!ended || saved.mine.length > 0);

  /** Going over the branch's stock, when it is known, plays a warning (#61). */
  function checkStock(p: Product, qty: Decimal, available?: string | number | null) {
    const stock = available ?? p.current_qty;
    if (stock == null || qty.lte(stock)) return true;
    toast("warning", D(stock).gt(0) || D(p.expired_qty).gt(0) || D(p.held_qty).gt(0)
      ? stockWords(D(stock), p.unit, p, en, p.name) : tf("«{name}» غير متوفر في مخزون هذا الفرع", { name: p.name }));
    return false;
  }

  function setQty(p: Product, qty: string) {
    if (checkStock(p, D(qty))) sound.click();
    setCart((c) => c.map((x) => (x.product.id === p.id ? { ...x, qty } : x)));
  }

  /** Adds a product, or says why not (false); `qty` is 1, a quantity typed before the code, or a weight from a scale label. */
  function addToCart(p: Product, qty = "1", available?: string | null, price?: string): boolean {
    const line = cart.find((x) => x.product.id === p.id);
    if (!price && !(line ? unitPrice(line).gt(0) : hasPrice(p, mode))) {
      sound.error();
      if (override) setPriceNow({ product: p, qty, available });
      else toast("warning", noPrice.unpriced(p.name));
      return false;
    }
    const inCart = line?.qty ?? "0";
    if (checkStock(p, D(inCart).plus(qty), available)) sound.scan();
    setSelectedId(p.id);
    setCart((c) => {
      const i = c.findIndex((x) => x.product.id === p.id);
      if (i >= 0) {
        const next = [...c];
        next[i] = { ...next[i], qty: D(next[i].qty).plus(qty).toString(), ...(price && { price }) };
        return next;
      }
      return [...c, { product: p, qty, ...(price && { price }) }];
    });
    return true;
  }

  /** A barcode, or (retail) a weighing-scale label with the weight in it; null when no product has it. */
  function lookUp(code: string) {
    return orFromDevice<{ product: Product; qty: string; available: string | null } | null>(
      () => api.get(`/pos/scan/${encodeURIComponent(code)}`, { warehouse_id: warehouseId || undefined }, { timeoutMs: 5000 }),
      (c) => {
        const hit = scanKept(c, code);
        return hit && { ...hit, available: availableQty(hit.product, warehouseId, saved.mine)?.toString() ?? null };
      },
    ).catch((e) => { if (e instanceof ApiError && e.status === 404) return null; throw e; });
  }

  const scanBarcode = (typed: string, sure?: boolean, last?: string) => { void scans.scanning((dropped) => addScanned(dropped, typed, sure, last)); };

  /** False when it added nothing. */
  async function addScanned(dropped: () => boolean, typed: string, sure = true, last?: string): Promise<boolean> {
    const { times, code } = splitScan(typed);
    if (!code) return false;
    const behind = last === code ? undefined : last;
    // Now, not when the answer comes: the next code may be half typed by then.
    setSearch("");
    barcodeRef.current?.focus();
    const miss = (missedCode: MissedCode) => {
      sound.error();
      setMissed((m) => [...m.filter((x) => x.code !== missedCode.code), missedCode]);
    };
    try {
      const r = (await lookUp(code)) ?? (behind ? await lookUp(behind) : null);
      if (dropped()) return false;
      if (!r) {
        // A name and Enter: not a scan. It goes back, with the products it found.
        if (/[^!-~]|^\D+$/.test(code) && !behind) {
          sound.error();
          if (!barcodeRef.current?.value) setSearch(typed);
        } else miss({ code: behind ?? code, why: sure ? "unknown" : "cut" });
        return false;
      }
      const whole = behind ?? code;
      setMissed((m) => m.filter((x) => !x.code.includes(whole) && !(x.why === "cut" && whole.includes(x.code))));
      const read = times === null ? { qty: D(r.qty).gt(0) ? D(r.qty).toString() : "1" } : readQty(times, inFractions(r.product));
      if ("qty" in read) {
        return addToCart(r.product, read.qty, r.available);
      }
      if (read.issue === "two") {
        miss({ code: whole, why: "two", of: { typed: times!.trim(), name: r.product.name, unit: r.product.unit } });
        return false;
      }
      sound.error();
      toast("warning", read.issue === "whole"
        ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name: r.product.name, unit: r.product.unit })
        : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر"));
    } catch (e) {
      if (!dropped()) miss({ code: behind ?? code, why: "error", error: (e as Error).message });
    }
    return false;
  }

  const [queueOpen, setQueueOpen] = useState(false);
  // One this till is recording or has just told of isn't unfinished.
  const [paying, setPaying] = useState(false);
  const unfinished = paying || savedSale || saleDone ? undefined : saved.unfinished[0];
  const [hardwareModalOpen, setHardwareModalOpen] = useState(false);
  const [shortcutsModalOpen, setShortcutsModalOpen] = useState(false);

  const scannable = !ended && !payOpen && !resumeOpen && !confirmClear && !hardwareModalOpen && !shortcutsModalOpen && !savedSale && !queueOpen && !unfinished;
  useBarcodeReader(scanBarcode, { box: barcodeRef, enabled: scannable });

  const rxNeeds = pharmacy ? prescriptionNeeds(cart.map((i) => i.product)) : { rx: [], controlled: [], required: [] };
  const rxMissing = rxNeeds.required.some((k) => !rx[k]?.trim());
  // One patient's prescription is never the next one's, however the cart was emptied.
  useEffect(() => { if (!cart.length) setRx({}); }, [cart.length]);

  const inFractions = (p: Product) => soldInFractions(p, settings.fractionalUnits);
  const unitPrice = (i: CartItem) => linePrice(i, mode, override);
  // VAT as the server will store it (ADR-014 D6): with prices including VAT (the default) the total
  // is unchanged and shows the tax it contains; with prices excluding VAT the tax is added on top.
  const vat = useVat();
  const sums = useMemo(() => {
    const lines = cart.map((i) => {
      const amount = lineAmount(i, mode, override);
      return { name: i.product.name, code: i.product.tax_code ?? null, amount, off: discountOf(i.discount, amount) };
    });
    const before = lines.reduce((s, l) => s.plus(l.amount), D(0));
    const goods = lines.reduce((s, l) => s.plus(l.amount.minus(l.off)), D(0));
    const whole = discountOf(saleDiscount, goods);
    return {
      lines, before, goods, whole, off: before.minus(goods).plus(whole),
      vat: sumTaxes(documentTaxes(lines.map((l) => ({ amount: l.amount.minus(l.off), code: l.code })), whole, vat.data)),
    };
  }, [cart, mode, vat.data, override, saleDiscount]);
  const vatTotals = sums.vat;
  const total = vatTotals.gross;
  const subtotalBeforeDiscount = sums.before;
  const totalDiscount = sums.off;

  const payment = usePayment({ total, sums, discount: saleDiscount, setDiscount: setSaleDiscount, maxDiscount, cashAllowed: gate.cashAllowed, customerId });
  const { isCredit, setIsCredit, cashInput, setCashInput, split, setSplit, onCredit, settled } = payment;
  // «آجل» is kept for this cart while its payment window is closed, and never for the next one.
  useEffect(() => { if (!cart.length) setIsCredit(false); }, [cart.length, setIsCredit]);

  const cashIssue = readMoney(cashInput).unread ? UNREAD : null;

  function persistHeld(bills: HeldBill[]) {
    setHeld(bills);
    localStorage.setItem(HELD_KEY, JSON.stringify(bills));
  }

  function handleHoldBill() {
    if (!cart.length) return;
    sound.hold();
    persistHeld([...held, { id: String(Date.now()), cart, discount: saleDiscount, mode, rx, at: new Date().toISOString() }]);
    setCart([]);
    setSaleDiscount(null);
    setCustomerId(""); // the next cart is someone else's
    toast("info", "تم تعليق الفاتورة بنجاح");
  }

  /** What the server would refuse is said before the customer pays. */
  function sellable(): boolean {
    const why = noPrice.inCart(cart, mode, override);
    if (!why) return withinDiscount();
    sound.error();
    toast("warning", why);
    return false;
  }

  /** A discount can pass the role's maximum later (a smaller quantity, a role changed): said before paying. */
  function withinDiscount(): boolean {
    // Taken when it fitted, and the quantity, the price or the cart got smaller since.
    const line = cart.find((i) => tooMuch(i.discount, lineAmount(i, mode, override)));
    if (line || tooMuch(saleDiscount, sums.goods)) {
      sound.error();
      toast("warning", line ? tf("خصم «{name}» بقى أكبر من تمنه. عدّله الأول.", { name: line.product.name }) : t("الخصم بقى أكبر من الفاتورة كلها. عدّله الأول."));
      return false;
    }
    const over = sums.off.gt(0) ? overLimit(sums.lines, sums.whole, maxDiscount) : null;
    if (!over) return true;
    sound.error();
    toast("warning", over.name
      ? tf("خصم «{name}» أكبر من أقصى خصم لدورك ({max}%)", { name: over.name, max: maxDiscount })
      : tf("الخصم على الفاتورة أكبر من أقصى خصم لدورك ({max}%)", { max: maxDiscount }));
    return false;
  }

  function restOnCredit() {
    sound.click();
    payment.restOnCredit();
    requestAnimationFrame(() => document.getElementById("pos-credit-customer")?.focus());
  }

  const scans = useAfterScans((next: { credit: boolean } | { cash: number | "all" } | "hold") => {
    if (next === "hold") handleHoldBill();
    else if ("credit" in next) openPaymentModal(next.credit);
    else if (sellable()) {
      payment.payBy(false);
      handleQuickTender(next.cash === "all" ? total.toNumber() : next.cash);
      setPayOpen(true);
    }
  });

  /** Pays or holds. What is being typed in the cart is kept first, and a price or a discount that can't be taken stops it. */
  function start(next: Parameters<typeof scans.after>[0]) {
    if (priceNow) { sound.error(); return; } // a price is being asked for
    const field = document.activeElement as HTMLElement | null;
    if (field?.dataset.cartNumber) flushSync(() => field.blur());
    const refused = document.querySelector<HTMLElement>("[data-cart-number][aria-invalid=true]");
    if (refused) { sound.error(); refused.focus(); } else scans.after(next);
  }

  function openPaymentModal(asCredit: boolean) {
    if (!cart.length || !gate.canPay) {
      sound.error();
      if (gate.message) toast("warning", gate.message);
      return;
    }
    if (!sellable()) return;
    sound.click();
    payment.payBy(asCredit);
    setPayOpen(true);
  }

  function editQty(productId: string) {
    setSelectedId(productId);
    // A discount being typed is kept first: its box is where the quantity goes back to.
    flushSync(() => (document.activeElement as HTMLElement | null)?.blur());
    document.getElementById(quantityFieldId(productId))?.focus();
  }

  function editDiscount(what: string) {
    if (what !== WHOLE_SALE) setSelectedId(what);
    document.getElementById(discountControlId(what))?.click();
  }

  // Keyboard navigation & hardware hotkeys. In place as soon as the cart is on screen: an effect that runs
  // after it would let F2 right behind a scan act on the cart from before.
  useLayoutEffect(() => {
    function onKey(e: KeyboardEvent) {
      // While a sale is being recorded, or one is waiting to be read about, nothing changes under it.
      if (checkout.isPending || unfinished) {
        if (/^F([1-46-9]|10)$/.test(e.key)) e.preventDefault();
        return;
      }
      if (ended) return;
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA";
      // Cart keys work from the (empty) scan box too, so the cashier never has to leave it;
      // a scan or a typed search is never taken over.
      const scanBoxEmpty = e.target === barcodeRef.current && !barcodeRef.current?.value;
      const dialogOpen = payOpen || resumeOpen || confirmClear || hardwareModalOpen || shortcutsModalOpen || queueOpen || !!savedSale || !!saleDone || !!unfinished || !!priceNow;
      const cartKeys = (!typing || scanBoxEmpty) && !dialogOpen && !e.ctrlKey && !e.metaKey && !e.altKey;
      const picked = cart.findIndex((x) => x.product.id === selectedId);
      const sel = picked >= 0 ? picked : cart.length - 1;

      if (cartKeys && sel >= 0 && (e.key === "+" || e.key === "-" || e.key === "*" || (e.key === "/" && discounts) || e.key === "Delete" || e.key === "ArrowUp" || e.key === "ArrowDown")) {
        e.preventDefault();
        sound.click();
        if (e.key === "+") setQty(cart[sel].product, stepQty(cart[sel].qty, 1));
        else if (e.key === "-") setQty(cart[sel].product, stepQty(cart[sel].qty, -1));
        else if (e.key === "*") editQty(cart[sel].product.id);
        else if (e.key === "/") editDiscount(cart[sel].product.id);
        else if (e.key === "Delete") {
          setCart((c) => c.filter((_, j) => j !== sel));
          setSelectedId(cart[sel + 1]?.product.id ?? cart[sel - 1]?.product.id ?? null);
        } else {
          const next = Math.min(cart.length - 1, Math.max(0, sel + (e.key === "ArrowDown" ? 1 : -1)));
          setSelectedId(cart[next].product.id);
        }
        return;
      }
      if (cartKeys && e.key === "?") {
        e.preventDefault();
        setShortcutsModalOpen(true);
        return;
      }

      if (e.key === "F1") {
        e.preventDefault();
        barcodeRef.current?.focus();
        barcodeRef.current?.select();
      } else if (e.key === "F2") {
        e.preventDefault();
        if (payOpen) {
          if (!payBlocked) pay(); else sound.error();
        } else {
          start({ credit: false });
        }
      } else if (e.key === "F3") {
        e.preventDefault();
        if (!payOpen) {
          start({ credit: true });
        }
      } else if (e.key === "F4") {
        e.preventDefault();
        if (cart.length) {
          start("hold");
        } else if (held.length) {
          sound.click();
          setResumeOpen(true);
        }
      } else if (e.key === "F6") {
        e.preventDefault();
        if (sel >= 0 && !dialogOpen) editQty(cart[sel].product.id);
      } else if (e.key === "F7") {
        e.preventDefault();
        if (lastSale) {
          sound.click();
          printReceipt(lastSale.id);
        } else {
          toast("info", "لا توجد فاتورة سابقة في هذه الجلسة لإعادة طباعتها");
        }
      } else if (e.key === "F8") {
        e.preventDefault();
        if (dialogOpen) return; // the total would change under the payment
        sound.click();
        setMode((m) => (m === "retail" ? "wholesale" : "retail"));
      } else if (e.key === "F9") {
        e.preventDefault();
        if (cart.length) {
          sound.click();
          setConfirmClear(true);
        }
      } else if (e.key === "F10") {
        e.preventDefault();
        sound.click();
        setHardwareModalOpen(true);
      } else if (e.key === "Escape") {
        if (hardwareModalOpen) setHardwareModalOpen(false);
        else if (shortcutsModalOpen) setShortcutsModalOpen(false);
        else if (queueOpen) setQueueOpen(false);
        else if (savedSale) setSavedSale(null);
        else if (payOpen) setPayOpen(false);
        else if (resumeOpen) setResumeOpen(false);
        else if (confirmClear) setConfirmClear(false);
        else if (!typing && cart.length) {
          setConfirmClear(true);
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  // One id per sale being checked out: kept while the same cart is retried (a lost answer, a
  // double click), new once the cart changes or the sale is done.
  const localIdRef = useRef<string | null>(null);
  const broughtBackAs = useRef<string | null>(null);
  useEffect(() => {
    localIdRef.current = broughtBackAs.current;
    broughtBackAs.current = null;
  }, [cart, mode, customerId, isCredit, saleDiscount]);

  const body = (soldAt?: string) => {
    if (!localIdRef.current) localIdRef.current = newLocalId();
    return buildSaleBody({
      warehouseId, shiftId: shift.data && shift.data.id !== LOCAL_SHIFT ? shift.data.id : null, mode, customerId, cart,
      payment: payment.request, extra: rxNeeds.rx.length ? rx : undefined,
      localId: localIdRef.current, overridePrice: override, wholeDiscount: sums.whole, soldAt,
    });
  };

  function clearSale() {
    localIdRef.current = null;
    setSaleDiscount(null);
    setCart([]); setPayOpen(false); payment.clear();
    setCustomerId(""); setRx({});
  }

  /** What the server would refuse, by the last sync: said now, as the sale can't be asked about. */
  function refuseHere(catalogue: Awaited<ReturnType<typeof keptCatalogue>>, payload: ReturnType<typeof body>) {
    const short = refusal(catalogue, cart, saved.mine, payload);
    if (short) throw new ApiError(400, tf("المخزون غير كافي لـ {name} (حسب آخر مزامنة: {available})", short));
    const owed = saved.waiting.filter((x) => x.payload.is_credit && x.payload.customer_id === customerId)
      .reduce((sum, x) => sum.plus(D(x.summary?.total)).minus(D(x.summary?.cash)), D(customer?.balance));
    if (isCredit && customer?.credit_limit && owed.plus(onCredit.owed).gt(customer.credit_limit)) {
      throw new ApiError(400, tf("تجاوز حد الائتمان للعميل حسب آخر مزامنة (الحد: {limit})", { limit: money(customer.credit_limit) }));
    }
  }

  /** The sale as the device keeps it: with the last sync's prices, and the cart. */
  function toKeep(payload: ReturnType<typeof body>, catalogue: Awaited<ReturnType<typeof keptCatalogue>>): NewSale {
    const user = useAuth.getState().user;
    return {
      payload: {
        ...payload,
        notes: `بيع دون اتصال ${writeWhen(new Date(tillTime(catalogue)), "ar", "short")}`,
        items: payload.items.map((i) => ({ ...i, offer: offerFor(catalogue, i.product_id) })),
      },
      in_shift: !!shift.data,
      user_id: user?.id,
      user_name: user?.full_name,
      summary: {
        total: payment.due.toFixed(2), cash: payment.cash.toFixed(2), customer: customer?.name ?? null,
        lines: cart.map((i) => ({ name: i.product.name, qty: i.qty, unit: i.product.unit })),
      },
      bill,
    };
  }

  // A sale that went out from a device that can't keep it, and got no answer.
  const sentRef = useRef<string | null>(null);

  const checkout = useMutation({
    networkMode: "always",
    onMutate: () => setPaying(true),
    mutationFn: async (): Promise<{ id: string; sale: SaleResult } | { id: string; saved: { total: string; change: string } }> => {
      const catalogue = await keptCatalogue(warehouseId);
      const payload = body(tillTime(catalogue));
      const online = isReachable();
      if (!online) refuseHere(catalogue, payload);
      beingPaid(payload.local_id);
      const done = await recordAtTill(toKeep(payload, catalogue), online, () => api.post<SaleResult>("/sales", payload, { timeoutMs: SALE_TIMEOUT_MS }))
        .catch((e) => {
          if (!(e instanceof NotKept)) throw e;
          if (e.sent) sentRef.current = payload.local_id;
          void checkConnection();
          throw new ApiError(0, sentRef.current === payload.local_id
            ? t("انقطع الاتصال قبل أن يظهر رقم الفاتورة. لا تغلق الصفحة واضغط التأكيد مرة أخرى: لن تُسجَّل مرتين.")
            : t("تعذر حفظ الفاتورة على هذا الجهاز. لا تسلّم البضاعة قبل عودة الاتصال، أو سجّل البيع على ورق."));
        });
      if ("recorded" in done) return { id: done.id, sale: done.recorded };
      if (isUnreachable(done.why)) { noteConnection(false); void checkConnection(); }
      else if (done.why instanceof ApiError && done.why.status === 401) toast("warning", t("انتهت الجلسة. الفاتورة محفوظة على الجهاز، وتُرسل بعد دخولك من جديد."));
      else if (done.why) toast("warning", tf("لم يتأكد تسجيلها، وستُرسل من جديد: {why}", { why: (done.why as Error).message }));
      void navigator.storage?.persist?.().catch(() => undefined);
      return { id: done.id, saved: { total: payment.due.toFixed(2), change: payment.change.toFixed(2) } };
    },
    onSuccess: (r) => {
      sound.success();
      clearSale();
      shownRef.current = r.id;
      if ("saved" in r) {
        setSavedSale(r.saved);
        return;
      }
      setSaleDone(r.sale);
      setLastSale(r.sale);
      toast("success", `تم البيع — فاتورة ${r.sale.invoice_number}`);
      qc.invalidateQueries({ queryKey: ["sales"] });
      qc.invalidateQueries({ queryKey: ["report"] });
      qc.invalidateQueries({ queryKey: ["till-kept"] });
    },
    onError: () => {
      sound.error();
      void qc.invalidateQueries({ queryKey: ACCESS_KEY }); // refused because the plan has just ended?
    },
    onSettled: () => setPaying(false),
  });

  // The sale is off the cashier's mind, and a recorded one off the device, once its dialog is on screen.
  const shownRef = useRef<string | null>(null);
  useEffect(() => {
    if (!shownRef.current || !(savedSale || saleDone)) return;
    void told(shownRef.current);
    shownRef.current = null;
  }, [savedSale, saleDone]);

  const bill: Bill = { cart, mode, discount: saleDiscount, isCredit, customerId, rx };
  /** Puts a cart back where it was, or with the held bills if there is another one (`why`). */
  function putBack(back: Bill, why: string) {
    if (cart.length) {
      persistHeld([...held, { id: String(Date.now()), cart: back.cart, discount: back.discount, mode: back.mode, rx: back.rx, at: new Date().toISOString() }]);
      toast("info", why);
      return;
    }
    setCart(back.cart); setMode(back.mode); setSaleDiscount(back.discount);
    setIsCredit(back.isCredit); setCustomerId(back.customerId); setRx(back.rx);
  }
  const beingPaid = useOpenCart(userId, bill, cart.length > 0, ({ bill: open, localId }) => {
    if (!cart.length) broughtBackAs.current = localId ?? null;
    putBack(open, t("السلة المفتوحة في نافذة أُغلقت وُضعت في الفواتير المعلقة"));
  });

  const payBlocked = checkout.isPending || rxMissing || payment.blocked;

  /** Completes the sale; with auto_print_receipt on, the receipt opens in a tab made now (inside
   * the click or the key press, so the browser allows it) and filled once the sale is recorded. */
  function pay() {
    if (!sellable()) return;
    const win = settings.autoPrintReceipt ? window.open("about:blank", "_blank") : null;
    checkout.mutate(undefined, {
      onSuccess: async (r) => {
        if ("saved" in r) { win?.close(); return; }
        if (!settings.autoPrintReceipt) return;
        if (!win) {
          toast("warning", "تعذر فتح الطباعة التلقائية — اسمح للمتصفح بفتح النوافذ ثم اطبع من زر الطباعة");
          return;
        }
        try {
          const { token } = await api.post<{ token: string }>("/auth/print-token", {});
          win.location.href = `${apiUrl(receiptPath(r.sale.id))}?${new URLSearchParams({ ...receiptParams(), token })}`;
        } catch (e) {
          win.close();
          toast("error", (e as Error).message);
        }
      },
      onError: () => win?.close(),
    });
  }

  const saveQuotation = useMutation({
    mutationFn: () => api.post<SaleResult>("/sales/quotations", body()),
    onSuccess: (r) => {
      sound.success();
      setSaleDone(r);
      setSaleDiscount(null);
      setCart([]); setPayOpen(false); payment.clear();
      setCustomerId("");
      toast("success", `تم حفظ عرض السعر ${r.invoice_number}`);
      qc.invalidateQueries({ queryKey: ["sales"] });
    },
    onError: () => {
      sound.error();
    },
  });

  const openShift = useMutation({
    networkMode: "always",
    mutationFn: async () => {
      const start = { warehouse_id: openShiftFor!.id, initial_amount: (readMoney(initialAmount).amount ?? D(0)).toString() };
      if (isReachable()) {
        try {
          return await api.post("/shifts/open", start, { timeoutMs: SALE_TIMEOUT_MS });
        } catch (e) {
          if (!isUnreachable(e)) throw e;
          noteConnection(false);
        }
      }
      await savePendingShift({ ...start, at: tillTime(await keptCatalogue(openShiftFor!.id)) });
      toast("info", t("فُتحت الوردية على هذا الجهاز، وتُسجَّل عند عودة الاتصال"));
    },
    onSuccess: () => {
      sound.success();
      void sendWaiting(); // sales that were waiting for an open shift
      setOpenShiftFor(null);
      qc.invalidateQueries({ queryKey: ["shift"] });
    },
  });

  const creditWarning =
    isCredit && customer && customer.credit_limit
      ? D(customer.balance).plus(onCredit.owed).gt(D(customer.credit_limit))
      : false;

  // Numpad input helper for cash tender
  function handleNumpadPress(val: string) {
    sound.click();
    if (val === "C") {
      setCashInput("");
    } else if (val === "DEL") {
      setCashInput((prev) => prev.slice(0, -1));
    } else if (val === ".") {
      if (!cashInput.includes(".")) setCashInput((prev) => (prev ? prev + "." : "0."));
    } else {
      setCashInput((prev) => (prev === "0" ? val : prev + val));
    }
  }

  function handleQuickTender(amount: number) {
    sound.click();
    setCashInput(amount.toFixed(2));
  }

  if (noBranch) return <NoBranch title="نقطة البيع" />;

  // Payments by wallet, bank or cheque: with cash, or as a down payment brought along to a credit sale.
  const splitPanel = (
    <div className="rounded-xl border border-line bg-card p-3 space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold">دفع عبر محفظة أو حساب بنكي</span>
        <button
          type="button"
          onClick={() => {
            sound.click();
            setSplit((s) => [...s, { method: "wallet", amount: payment.remaining.gt(0) ? payment.remaining.toFixed(2) : "", wallet_id: wallets.data?.[0]?.id ?? "" }]);
          }}
          className="text-xs font-bold text-primary hover:underline"
        >
          + إضافة دفعة
        </button>
      </div>

      {!split.length && !cashInput && (
        <div>
          <Select value={payment.walletId} onChange={(e) => { sound.click(); payment.setWalletId(e.target.value); }}>
            <option value="">— اختيار محفظة للدفع الكامل —</option>
            {wallets.data?.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.type})</option>)}
          </Select>
        </div>
      )}

      {split.map((p, i) => (
        <div key={i} className="flex flex-wrap items-center gap-2 pt-1 border-t border-border/40">
          <Select
            className="w-auto text-xs"
            value={p.method}
            onChange={(e) => setSplit((s) => s.map((x, j) => (j === i ? { ...x, method: e.target.value } : x)))}
          >
            <option value="wallet">محفظة إلكترونية</option>
            <option value="bank">تحويل بنكي / فوري</option>
            <option value="cheque">شيك</option>
            {gate.cashAllowed && <option value="cash">نقدي إضافي</option>}
          </Select>

          {p.method === "wallet" && (
            <Select
              className="w-auto text-xs"
              value={p.wallet_id}
              onChange={(e) => setSplit((s) => s.map((x, j) => (j === i ? { ...x, wallet_id: e.target.value } : x)))}
            >
              <option value="">اختر المحفظة</option>
              {wallets.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </Select>
          )}

          <Input
            className="num font-mono w-24 text-xs font-bold"
            inputMode="decimal"
            placeholder="المبلغ"
            aria-label={t("المبلغ")}
            {...wrong(`pos-split-${i}`, readMoney(p.amount).unread ? UNREAD : null)}
            value={p.amount}
            onChange={(e) => setSplit((s) => s.map((x, j) => (j === i ? { ...x, amount: e.target.value } : x)))}
          />

          <button
            type="button"
            onClick={() => { sound.click(); setSplit((s) => s.filter((_, j) => j !== i)); }}
            className="rounded p-1 text-destructive-ink hover:bg-destructive/10"
            aria-label="حذف الدفعة"
          >
            <X size={14} />
          </button>
          <Under of={`pos-split-${i}`} text={readMoney(p.amount).unread ? UNREAD : null} className="basis-full" />
        </div>
      ))}
    </div>
  );

  return (
    <div className="flex flex-col gap-3 pb-24 lg:pb-2">
      {/* ── Terminal Hardware Shortcut Ribbon ── */}
      <div className="precision-glass flex flex-wrap items-center justify-between gap-2 rounded-xl px-3 py-2 text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex items-center gap-1.5 font-bold text-foreground">
            {!ended && <span className="size-2 rounded-full bg-emerald-500 animate-pulse" aria-hidden />}
            {t("نقطة البيع")}
          </span>
          {keys && !ended && (<>
          <span className="text-border">|</span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => barcodeRef.current?.focus()}>
            <Kbd>F1</Kbd> بحث
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => start({ credit: false })}>
            <Kbd>F2</Kbd> كاش
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => start({ credit: true })}>
            <Kbd>F3</Kbd> آجل
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => (cart.length ? start("hold") : setResumeOpen(true))}>
            <Kbd>F4</Kbd> {cart.length ? "تعليق" : "استئناف"}
            {held.length > 0 && <span className="num size-4 rounded-full bg-warning/20 text-warning-ink text-[10px] font-black grid place-items-center">{held.length}</span>}
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground" title="على السطر المحدد في السلة؛ * لكتابة الكمية، ↑ ↓ لتغيير السطر، Delete لحذفه">
            <Kbd>+</Kbd><Kbd>-</Kbd><Kbd>*</Kbd> الكمية
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => lastSale && printReceipt(lastSale.id)}>
            <Kbd>F7</Kbd> آخر إيصال
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => { sound.click(); setMode(m => m === "retail" ? "wholesale" : "retail"); }}>
            <Kbd>F8</Kbd> {mode === "retail" ? "تجزئة" : "جملة"}
          </span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => cart.length && setConfirmClear(true)}>
            <Kbd>F9</Kbd> تفريغ
          </span>
          <span className="text-border">|</span>
          <span className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition cursor-pointer" onClick={() => { sound.click(); setHardwareModalOpen(true); }}>
            <Kbd>F10</Kbd> <Printer size={12} /> الطابعة والورق
          </span>
          <button
            onClick={() => { sound.click(); setShortcutsModalOpen(true); }}
            className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground transition px-1.5 py-0.5 rounded hover:bg-white/5"
            title="دليل اختصارات الكاشير"
          >
            <Keyboard size={12} /> الاختصارات
          </button>
          <span
            className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-600 dark:text-emerald-400 border border-emerald-500/20"
            title="القارئ يعمل باستمرار في الخلفية"
          >
            <span className="size-1.5 rounded-full bg-emerald-500 animate-ping" />
            القارئ نشط
          </span>
          </>)}
          {/* On touch and narrow screens: no keys, and only what nothing else on the screen does. */}
          {!keys && !ended && [
            { on: held.length > 0, label: `${t("استئناف")} (${held.length})`, act: () => { sound.click(); setResumeOpen(true); } },
            { on: !!lastSale, label: t("آخر إيصال"), act: () => lastSale && printReceipt(lastSale.id) },
            { on: cart.length > 0, label: t("تفريغ"), act: () => { sound.click(); setConfirmClear(true); } },
            { on: true, label: t("الطابعة والورق"), act: () => { sound.click(); setHardwareModalOpen(true); } },
          ].filter((x) => x.on).map((x) => (
            <button key={x.label} type="button" onClick={x.act} className="min-h-11 rounded-md px-2 text-muted-foreground hover:text-foreground">{x.label}</button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {branchName && (
            <span className="flex items-center gap-1.5 rounded-lg border border-border/70 bg-secondary/40 px-2.5 py-1 text-xs font-semibold text-foreground">
              <Building2 className="size-3.5 text-primary shrink-0" />
              <span>{branchName}</span>
            </span>
          )}

          {shift.data ? (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
              <span className="size-1.5 rounded-full bg-emerald-500" />
              {t("وردية نشطة")}
            </span>
          ) : canOpenShift && (
            <button
              onClick={() => { sound.click(); setOpenShiftFor(warehouses.find((w) => w.id === warehouseId) ?? null); }}
              className="inline-flex items-center gap-1 rounded-full bg-amber-500/15 px-2.5 py-0.5 pointer-coarse:min-h-11 pointer-coarse:px-4 text-[11px] font-bold text-amber-800 dark:text-amber-400 hover:bg-amber-500/25 transition"
            >
              {t("وردية مغلقة — فتح الآن")}
            </button>
          )}

          <SavedSalesChips onOpen={() => setQueueOpen(true)} />
        </div>
      </div>

      {!ended && <ConnectionNotice syncedAt={kept.data?.at} />}

      {/* Main split grid: Catalog & Fast Scanner on Left / Mechanical Receipt on Right */}
      {ended && <SellingEnded canClose={can("shifts") && !!shift.data && shift.data.id !== LOCAL_SHIFT} />}
      <div className={ended ? "hidden" : "pos-layout-grid"}>
        {/* ── Catalog & Barcode Engine ── (columns follow this column's width, not the window's: #59) */}
        <div className="@container min-w-0 space-y-3">
          {/* Scanner search control card */}
          <div className="precision-surface rounded-xl p-3">
            <div className="flex flex-wrap items-center gap-2">
              <form
                onSubmit={(e) => { e.preventDefault(); if (scannable) scanBarcode(barcodeRef.current?.value ?? ""); }}
                className="flex min-w-[260px] flex-1 items-center gap-2"
              >
                <InputGroup className="h-10 pointer-coarse:h-12 flex-1 bg-background border-line focus-within:border-primary">
                  <InputGroupInput
                    ref={barcodeRef}
                    autoFocus
                    placeholder={`${pharmacy ? "امسح الباركود أو ابحث بالاسم التجاري / العلمي..." : "امسح الباركود أو ابحث بالاسم / الكود..."}${keys ? " [F1]" : ""}`}
                    aria-label="بحث أو باركود"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                    className="font-mono text-sm placeholder:font-sans"
                  />
                  <InputGroupAddon>
                    <span className="flex items-center gap-1 text-xs text-muted-foreground font-mono">
                      <ScanBarcode className="size-4 text-primary" />
                      <span className="hidden sm:inline">سريع</span>
                    </span>
                  </InputGroupAddon>
                </InputGroup>
              </form>

              {/* Wholesale / Retail toggle segmented */}
              <div className="flex h-10 pointer-coarse:h-12 overflow-hidden rounded-lg border border-line bg-secondary/50 p-0.5">
                {(["retail", "wholesale"] as const).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => { sound.click(); setMode(m); }}
                    className={`tactile-btn flex items-center gap-1 rounded-md px-3 py-1 text-xs font-bold transition ${
                      mode === m
                        ? "bg-card text-foreground shadow-sm ring-1 ring-border"
                        : "text-muted-foreground hover:text-foreground"
                    }`}
                  >
                    <span>{m === "retail" ? "تجزئة" : "جملة"}</span>
                  </button>
                ))}
              </div>
            </div>
            <MissedCodes codes={missed} onPick={(code, qty) => scanBarcode(`${qty}*${code}`)} onSeen={(code) => { setMissed((m) => m.filter((x) => x.code !== code)); barcodeRef.current?.focus(); }} />
          </div>

          {/* Products grid */}
          {branchError ? (
            <ErrorBox message={branchError.message} onRetry={() => reloadBranches()} />
          ) : products.isPending ? (
            <div className="grid grid-cols-2 gap-2.5 @sm:grid-cols-3 @xl:grid-cols-4" aria-busy="true" aria-label="جارٍ التحميل">
              {Array.from({ length: 8 }).map((_, i) => (
                <div key={i} className="flex flex-col gap-2 rounded-xl border border-line p-3">
                  <Skeleton className="aspect-square w-full rounded-lg" />
                  <Skeleton className="h-4 w-3/4" />
                  <Skeleton className="h-6 w-1/2" />
                </div>
              ))}
            </div>
          ) : products.isError ? (
            <ErrorBox message={(products.error as Error).message} onRetry={() => products.refetch()} />
          ) : !products.data!.items.length ? (
            <NoProducts searched={!!asked} />
          ) : (
            <Stagger className="grid grid-cols-2 gap-2.5 @sm:grid-cols-3 @xl:grid-cols-4" key={asked}>
              {products.data!.items.map((p) => {
                const currentPrice = listedPrice(p, mode).toString();
                const inCart = cart.find((i) => i.product.id === p.id);
                return (
                  <StaggerItem key={p.id} className="h-full">
                    <button
                      onClick={() => addToCart(p)}
                      className="tactile-btn group relative flex h-full w-full flex-col overflow-hidden rounded-xl border border-line bg-card text-start transition-all hover:border-primary/60 hover:shadow-md"
                    >
                      {inCart && (
                        <div className="num absolute top-2 end-2 z-10 flex h-6 min-w-6 px-1.5 items-center justify-center rounded-full bg-primary text-xs font-black text-primary-foreground shadow">
                          {fq(inCart.qty)}
                        </div>
                      )}
                      <div className="relative aspect-[4/3] w-full bg-secondary/40 overflow-hidden">
                        {p.image_url && reachable ? (
                          <img
                            src={p.image_url}
                            alt=""
                            className="h-full w-full object-cover transition-transform duration-200 group-hover:scale-105"
                            loading="lazy"
                          />
                        ) : (
                          <div className="grid h-full place-items-center text-muted-foreground/40">
                            <Package size={32} strokeWidth={1.5} />
                          </div>
                        )}
                        {p.barcode && (
                          <span className="num font-mono absolute bottom-1 start-1.5 rounded bg-background/80 px-1 py-0.5 text-[9px] text-muted-foreground backdrop-blur">
                            {p.barcode}
                          </span>
                        )}
                      </div>
                      <div className="flex flex-1 flex-col gap-1 p-2.5">
                        <span className="line-clamp-2 min-h-9 text-xs font-bold leading-tight group-hover:text-primary transition-colors">
                          {p.name}
                        </span>
                        {pharmacy && <DrugInfo product={p} compact />}
                        <div className="mt-auto flex items-baseline justify-between gap-1 pt-1 border-t border-border/40">
                          {hasPrice(p, mode) ? (
                            <span className="num font-mono text-sm font-extrabold text-foreground">
                              {money(currentPrice)} <span className="text-[10px] font-sans text-muted-foreground font-normal">ج.م</span>
                            </span>
                          ) : <span className="text-xs font-bold text-warning-ink">{t("من غير سعر")}</span>}
                          <span className="text-[10px] text-muted-foreground">{p.unit}</span>
                        </div>
                      </div>
                    </button>
                  </StaggerItem>
                );
              })}
            </Stagger>
          )}
        </div>

        {/* ── Mechanical Receipt Slip (The Cart) ── */}
        <div className="hidden lg:flex flex-col gap-3 sticky top-14 self-start max-h-[calc(100svh-4rem-3rem)] overflow-y-auto">
          <div className="receipt-paper flex flex-1 min-h-0 flex-col rounded-2xl overflow-hidden">
            {/* Receipt Top Header */}
            <header className="border-b border-border/80 bg-card p-3.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="flex size-7 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <ShoppingCart className="size-4" />
                  </div>
                  <div>
                    <h2 className="text-xs font-bold leading-none">إيصال البيع الفوري</h2>
                    <p className="num text-[10px] text-muted-foreground mt-0.5">
                      {mode === "retail" ? "بيع تجزئة" : "بيع جملة"} · {warehouses.find(w => w.id === warehouseId)?.name ?? "الفرع"}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-1.5">
                  {held.length > 0 && (
                    <button
                      onClick={() => { sound.click(); setResumeOpen(true); }}
                      className="tactile-btn flex items-center gap-1 rounded-md border border-warning/40 bg-warning/10 px-2 py-1 text-xs font-bold text-warning-ink hover:bg-warning/20"
                      title="استئناف الفواتير المعلقة [F4]"
                    >
                      <Pause size={12} />
                      <span className="num">{held.length}</span>
                    </button>
                  )}
                  {cart.length > 0 && (
                    <button
                      onClick={() => { sound.click(); setConfirmClear(true); }}
                      className="tactile-btn flex items-center justify-center rounded-md border border-line p-1 pointer-coarse:size-11 text-muted-foreground hover:bg-destructive/10 hover:text-destructive-ink hover:border-destructive/30"
                      title="تفريغ السلة [F9]"
                    >
                      <Trash2 size={14} />
                    </button>
                  )}
                </div>
              </div>
            </header>

            {/* Shift missing warning strip if blocking */}
            {shiftMissing && gate.message && (
              <div role="status" className="border-b border-warning/30 bg-warning/10 px-3.5 py-2.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-bold text-amber-700 dark:text-amber-400">{gate.message}</span>
                  {canOpenShift && (
                    <button
                      onClick={() => { sound.click(); setOpenShiftFor(warehouses.find((w) => w.id === warehouseId) ?? null); }}
                      className="tactile-btn shrink-0 rounded bg-amber-600 px-2 py-0.5 pointer-coarse:min-h-11 pointer-coarse:px-4 text-xs font-bold text-white shadow-sm"
                    >
                      فتح وردية
                    </button>
                  )}
                </div>
                {!canOpenShift && settings.requireActiveShift && (
                  <p className="mt-1 text-muted-foreground">فتح الوردية يحتاج صلاحية «الورديات والدرج» — اطلبها من المدير.</p>
                )}
              </div>
            )}

            {/* Cart itemized list */}
            <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-1">
              {!cart.length ? (
                <div className="flex flex-col items-center justify-center py-16 text-center text-muted-foreground">
                  <div className="size-12 rounded-full border border-dashed border-line flex items-center justify-center mb-2">
                    <ScanBarcode className="size-6 text-muted-foreground/40" />
                  </div>
                  <p className="text-xs font-bold text-foreground">المسودة جاهزة للبدء</p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">{keys ? <>امسح الباركود أو اضغط <Kbd>F1</Kbd> للبحث</> : "امسح الباركود أو ابحث بالاسم"}</p>
                </div>
              ) : (
                <ul className="divide-y divide-border/40">
                  {cart.map((i, idx) => {
                    const price = unitPrice(i);
                    const changed = priceChanged(i, mode, override);
                    const { amount, off } = sums.lines[idx];
                    const lineTotal = amount.minus(off);
                    const selected = (cart.some((x) => x.product.id === selectedId) ? selectedId : cart[cart.length - 1]?.product.id) === i.product.id;
                    return (
                      <li
                        key={i.product.id}
                        aria-current={selected ? "true" : undefined}
                        onClick={() => setSelectedId(i.product.id)}
                        className={`group/line -mx-1.5 flex items-center justify-between gap-2 rounded-md px-1.5 py-2 text-xs transition-colors ${selected ? "bg-primary/6 ring-1 ring-primary/25" : ""}`}
                      >
                        <div className="min-w-0 flex-1">
                          <p className="truncate font-bold text-foreground">{i.product.name}</p>
                          {pharmacy && <DrugInfo product={i.product} compact />}
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 mt-0.5 font-mono text-[11px] text-muted-foreground">
                            {override && pricing === i.product.id ? (
                              <PriceField
                                name={i.product.name} value={price.toString()} onClose={() => setPricing(null)}
                                onPrice={(p) => setCart((c) => c.map((x, j) => (j === idx ? { ...x, price: p } : x)))}
                              />
                            ) : override ? (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); setPricing(i.product.id); }}
                                className="num rounded px-0.5 underline decoration-dotted underline-offset-2 hover:text-foreground"
                                title="تعديل سعر هذا السطر"
                                aria-label={`تعديل سعر ${i.product.name}`}
                              >
                                {money(price)} ج.م
                              </button>
                            ) : (
                              <span className="num">{money(price)} ج.م</span>
                            )}
                            {changed && (
                              <span className="rounded bg-warning/15 px-1 font-sans text-[10px] text-warning-ink" title={`سعر الصنف ${money(listedPrice(i.product, mode))}`}>
                                سعر معدّل
                              </span>
                            )}
                            <span>×</span>
                            <span className="num font-bold text-foreground">{fq(i.qty)}</span>
                            <span className="font-sans">{i.product.unit}</span>
                            {discounts && (
                              <DiscountControl
                                what={i.product.id} name={i.product.name} of={amount} value={i.discount} max={maxDiscount}
                                onSet={(discount) => setCart((c) => c.map((x, j) => (j === idx ? { ...x, discount } : x)))}
                                onDone={() => barcodeRef.current?.focus()} onWhole={() => editDiscount(WHOLE_SALE)}
                              />
                            )}
                          </div>
                        </div>

                        {/* Quantity Stepper & Line Total. The stepper makes room for the line's discount box. */}
                        <div className="flex shrink-0 items-center gap-2">
                          <div className="flex flex-wrap items-center rounded-lg border border-line bg-secondary/40 p-0.5 group-has-[[data-discount-kind]]/line:hidden">
                            <button
                              type="button"
                              onClick={() => setQty(i.product, stepQty(i.qty, -1))}
                              className="tactile-btn size-7.5 pointer-coarse:size-11 rounded-md flex items-center justify-center hover:bg-card text-muted-foreground hover:text-foreground active:scale-95 transition-all"
                              aria-label="تقليل الكمية"
                            >
                              <Minus size={13} />
                            </button>
                            <QuantityField
                              id={i.product.id} name={i.product.name} unit={i.product.unit} value={i.qty} fractions={inFractions(i.product)}
                              onSet={(qty) => setQty(i.product, qty)} onDone={() => barcodeRef.current?.focus()}
                            />
                            <button
                              type="button"
                              onClick={() => setQty(i.product, stepQty(i.qty, 1))}
                              className="tactile-btn size-7.5 pointer-coarse:size-11 rounded-md flex items-center justify-center hover:bg-card text-muted-foreground hover:text-foreground active:scale-95 transition-all"
                              aria-label="زيادة الكمية"
                            >
                              <Plus size={13} />
                            </button>
                          </div>

                          <span className="num font-mono text-xs font-black min-w-14 text-end text-foreground">
                            {money(lineTotal)}
                          </span>

                          <button
                            type="button"
                            onClick={() => {
                              sound.click();
                              setCart((c) => c.filter((_, j) => j !== idx));
                            }}
                            className="tactile-btn size-7.5 pointer-coarse:size-11 rounded-md flex items-center justify-center text-muted-foreground hover:bg-destructive/10 hover:text-destructive-ink active:scale-95 transition-all"
                            aria-label="حذف الصنف"
                          >
                            <X size={14} />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>

            {/* Perforation Line */}
            <div className="receipt-perforation mx-2 my-1" />

            {/* Receipt Summary Footer */}
            <div className="border-t border-border/80 bg-card p-3.5 space-y-3">
              {/* Calculations ledger breakdown */}
              <div className="space-y-1 text-xs">
                <div className="flex justify-between text-muted-foreground">
                  <span>
                    المجموع الجزئي (
                    {cart.every((i) => !inFractions(i.product))
                      ? `${cart.reduce((s, i) => s.plus(i.qty), D(0))} قطعة`
                      : itemCount(cart.length, tf)}
                    )
                  </span>
                  <span className="num font-mono">{money(subtotalBeforeDiscount)} ج.م</span>
                </div>
                {totalDiscount.gt(0) && (
                  <div className="flex justify-between text-emerald-600 dark:text-emerald-400 font-medium">
                    <span>إجمالي الخصم</span>
                    <span className="num font-mono">-{money(totalDiscount)} ج.م</span>
                  </div>
                )}
                {discounts && cart.length > 0 && (
                  <div className="flex justify-between text-muted-foreground">
                    <span>{t("على الفاتورة كلها")}</span>
                    <DiscountControl
                      what={WHOLE_SALE} name={t("الفاتورة كلها")} of={sums.goods} value={saleDiscount} max={maxDiscount}
                      onSet={setSaleDiscount} onDone={() => barcodeRef.current?.focus()}
                    />
                  </div>
                )}
                {vat.data?.vat_registered && cart.length > 0 && (
                  <div className="flex justify-between text-muted-foreground">
                    <span>{vat.data.prices_include_vat ? "منها ضريبة القيمة المضافة" : "ضريبة القيمة المضافة"}</span>
                    <span className="num font-mono">{vat.data.prices_include_vat ? "" : "+"}{money(vatTotals.tax)} ج.م</span>
                  </div>
                )}
                <div className="flex items-baseline justify-between pt-1 border-t border-border/40">
                  <span className="text-xs font-bold text-foreground">{vat.data?.vat_registered ? "الإجمالي شامل الضريبة" : "الإجمالي الصافي"}</span>
                  <div className="text-end">
                    <span className="num font-mono text-2xl font-black text-foreground tracking-tight">
                      {money(total)}
                    </span>
                    <span className="text-xs text-muted-foreground ms-1">ج.م</span>
                  </div>
                </div>
              </div>

              {/* Quick Cash Tender Bar */}
              {cart.length > 0 && gate.cashAllowed && (
                <div className="flex items-center gap-1.5 pt-1">
                  <span className="text-[10px] text-muted-foreground font-mono">نقدًا:</span>
                  {[50, 100, 200, 500].map((val) => (
                    <button
                      key={val}
                      type="button"
                      onClick={() => start({ cash: val })}
                      className="tactile-btn num flex-1 rounded border border-line bg-secondary/50 py-1 pointer-coarse:min-h-11 text-center font-mono text-[11px] font-bold hover:bg-primary/10 hover:border-primary/40 hover:text-primary transition"
                    >
                      {val}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => start({ cash: "all" })}
                    className="tactile-btn flex-1 rounded border border-line bg-secondary/50 py-1 pointer-coarse:min-h-11 text-center text-[10px] font-bold text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/10 transition"
                  >
                    بالضبط
                  </button>
                </div>
              )}

              {/* Action Buttons */}
              <div className="flex gap-2 pt-1">
                <Button
                  variant="outline"
                  className="tactile-btn text-xs px-3 pointer-coarse:h-12"
                  disabled={!cart.length}
                  onClick={() => start("hold")}
                  title="تعليق الفاتورة [F4]"
                >
                  <Pause size={14} />
                  <span>تعليق</span>
                  <Kbd className="ms-1 text-[9px]">F4</Kbd>
                </Button>

                <Button
                  className="tactile-btn flex-1 font-bold py-2.5 text-sm shadow-md pointer-coarse:h-12"
                  disabled={!cart.length || !gate.canPay}
                  onClick={() => start({ credit: isCredit })}
                >
                  {scans.waiting && <Spinner />}
                  <span>إتمام الدفع</span>
                  <Kbd className="ms-1.5">F2</Kbd>
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ── Mobile Fixed Sticky Bottom Action Bar ── */}
      <div className={`${ended ? "hidden" : "flex"} fixed inset-x-0 bottom-0 z-30 items-center justify-between gap-3 border-t border-line bg-background/95 px-4 py-2.5 pb-[max(0.75rem,env(safe-area-inset-bottom))] backdrop-blur lg:hidden shadow-lg`}>
        <div className="flex flex-col leading-tight">
          <span className="text-[10px] text-muted-foreground font-medium">الإجمالي الصافي</span>
          <span className="num font-mono text-lg font-black text-foreground">{money(total)} <span className="text-xs font-sans text-muted-foreground font-normal">ج.م</span></span>
        </div>
        <div className="flex items-center gap-2">
          {cart.length > 0 && (
            <Button
              variant="outline"
              className="tactile-btn h-10 pointer-coarse:h-12 px-3 text-xs"
              onClick={() => start("hold")}
              title="تعليق الفاتورة"
            >
              <Pause size={14} />
              <span>تعليق</span>
            </Button>
          )}
          <Button
            className="tactile-btn h-10 pointer-coarse:h-12 px-4 font-bold text-sm shadow-md"
            disabled={!cart.length || !gate.canPay}
            onClick={() => start({ credit: isCredit })}
          >
            {scans.waiting && <Spinner />}
            <span>إتمام الدفع</span>
          </Button>
        </div>
      </div>

      {/* ── High-Velocity Payment Modal with Cash Tender Numpad ── */}
      <Modal open={payOpen} onClose={() => { if (!checkout.isPending) setPayOpen(false); }} title="إتمام الدفع والمحاسبة">
        <div className="flex flex-col gap-4 pointer-coarse:gap-2.5">
          {/* Due hero banner */}
          <div className="precision-surface flex items-center justify-between rounded-xl p-4 pointer-coarse:py-2 bg-secondary/30">
            <div>
              <p className="text-xs text-muted-foreground font-medium">المطلوب سداده</p>
              <p className="num font-mono text-3xl font-black text-foreground mt-0.5">
                {money(total)} <span className="text-sm font-sans text-muted-foreground font-normal">ج.م</span>
              </p>
              {payment.gapTaken && (
                <p className="mt-1 text-xs text-muted-foreground">
                  {tf("بعد خصم {off} ج.م", { off: money(totalDiscount) })}{" "}
                  <button type="button" className="font-bold text-primary hover:underline" onClick={() => { sound.click(); payment.undoGap(); }}>{t("إلغاء الخصم")}</button>
                </p>
              )}
            </div>
            <div className="text-end text-xs text-muted-foreground">
              <span>{itemCount(cart.length, tf)}</span>
            </div>
          </div>

          {/* Payment method toggle: Cash/Wallet vs Credit (آجل) */}
          <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="طريقة الدفع">
            {([["cash", "نقدي / محفظة", false, Banknote], ["credit", "بيع آجل (على الحساب)", true, CalendarClock]] as const).map(
              ([key, label, credit, Icon]) => (
                <button
                  key={key}
                  type="button"
                  role="radio"
                  aria-checked={isCredit === credit}
                  onClick={() => { sound.click(); if (credit !== isCredit) payment.payBy(credit); }}
                  className={`tactile-btn flex items-center justify-center gap-2 rounded-xl border p-3 font-bold transition text-xs ${
                    isCredit === credit
                      ? "border-primary bg-primary/10 text-primary ring-2 ring-primary/20"
                      : "border-line bg-card text-muted-foreground hover:text-foreground"
                  }`}
                >
                  <Icon className="size-4" />
                  <span>{label}</span>
                </button>
              )
            )}
          </div>

          {/* If Credit Sale */}
          {isCredit ? (
            <div className="space-y-3 rounded-xl border border-line bg-card p-3.5">
              <div>
                <label htmlFor="pos-credit-customer" className="mb-1 block text-xs font-bold">العميل المستحق عليه الفاتورة</label>
                <Select id="pos-credit-customer" value={customerId} onChange={(e) => { sound.click(); setCustomerId(e.target.value); }}>
                  <option value="">— اختر العميل —</option>
                  {customers.data?.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} ({inCredit(c.balance, tf) ?? tf("المديونية: {amount}", { amount: moneyEGP(c.balance) })})</option>
                  ))}
                </Select>
              </div>

              {customer && (
                <div className="rounded-lg bg-secondary/50 p-2.5 text-xs space-y-1">
                  <div className="flex justify-between">
                    <span className="text-muted-foreground">الرصيد السابق:</span>
                    <AccountBalance value={customer.balance} />
                  </div>
                  {customer.credit_limit && (
                    <div className="flex justify-between">
                      <span className="text-muted-foreground">سقف الائتمان:</span>
                      <span className="num font-mono font-bold">{money(customer.credit_limit)} ج.م</span>
                    </div>
                  )}
                  <div className="flex justify-between border-t border-border/40 pt-1 font-bold">
                    <span>الرصيد الجديد المتوقع:</span>
                    <AccountBalance value={D(customer.balance).plus(onCredit.owed)} className="text-primary" />
                  </div>
                </div>
              )}

              {gate.cashAllowed && (
                <div>
                  <label htmlFor="pos-down-payment" className="mb-1 block text-xs font-bold">{t("المقدّم (نقدًا، إن وُجد)")}</label>
                  <InputGroup className="h-10 pointer-coarse:h-12">
                    <InputGroupInput
                      inputMode="decimal"
                      placeholder="0.00"
                      value={cashInput}
                      onChange={(e) => setCashInput(e.target.value)}
                      {...wrong("pos-down-payment", cashIssue ?? (onCredit.paidInFull ? "المقدّم يغطي الفاتورة كلها: اختر «نقدي / محفظة»." : null))}
                      className="num font-mono font-bold"
                    />
                    <InputGroupAddon>
                      <span className="text-xs text-muted-foreground">ج.م</span>
                    </InputGroupAddon>
                  </InputGroup>
                  <Under of="pos-down-payment" text={cashIssue ?? (onCredit.paidInFull ? "المقدّم يغطي الفاتورة كلها: اختر «نقدي / محفظة»." : null)} />
                </div>
              )}

              {split.length > 0 && splitPanel}

              {creditWarning && (
                <div className="flex items-center gap-2 rounded-lg bg-destructive/10 p-2.5 text-xs font-bold text-destructive-ink">
                  <TriangleAlert className="size-4 shrink-0" />
                  <span>تحذير: إجمالي المديونية يتجاوز سقف الائتمان المسموح لهذا العميل</span>
                </div>
              )}
            </div>
          ) : (
            /* If Cash / Split Sale */
            <div className="space-y-3">
              {!gate.cashAllowed && (
                <p role="status" className="rounded-lg border border-warning/40 bg-warning/10 p-2.5 text-xs font-medium text-warning-ink">{gate.message}</p>
              )}
              {/* Tender input + Quick denomination chips */}
              {gate.cashAllowed && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between pointer-coarse:-mt-2 text-xs">
                  <label className="font-bold">المبلغ المستلم نقداً</label>
                  <div className="flex items-center gap-2.5">
                    {cashInput && (
                      <button
                        type="button"
                        onClick={() => {
                          sound.click();
                          setCashInput("");
                        }}
                        className="pointer-coarse:min-h-11 pointer-coarse:min-w-11 text-xs font-medium text-muted-foreground hover:text-foreground transition-colors"
                      >
                        مسح
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => handleQuickTender(total.toNumber())}
                      className="pointer-coarse:min-h-11 text-xs font-bold text-primary hover:underline"
                    >
                      استلام المبلغ بالكامل
                    </button>
                  </div>
                </div>
                <InputGroup className="h-11 bg-card border-line focus-within:border-primary">
                  <InputGroupInput
                    type="text"
                    inputMode="decimal"
                    {...wrong("pos-received", cashIssue)}
                    value={cashInput}
                    onChange={(e) => setCashInput(e.target.value)}
                    placeholder="0.00"
                    className="num font-mono text-lg font-bold"
                  />
                  <InputGroupAddon>
                    <span className="text-xs text-muted-foreground font-mono">ج.م</span>
                  </InputGroupAddon>
                </InputGroup>
                <Under of="pos-received" text={cashIssue} />

                {/* Quick denomination chips */}
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {[20, 50, 100, 200, 500].map((amt) => (
                    <button
                      key={amt}
                      type="button"
                      onClick={() => handleQuickTender(amt)}
                      className="tactile-btn num rounded-md border border-line bg-secondary/50 px-2.5 py-1 pointer-coarse:min-h-11 pointer-coarse:min-w-11 pointer-coarse:flex-1 text-xs font-mono font-bold hover:border-primary/50 hover:bg-primary/10 transition"
                    >
                      {amt}
                    </button>
                  ))}
                  <button
                    type="button"
                    onClick={() => {
                      const cur = readMoney(cashInput).amount ?? D(0);
                      const nextRound = Math.ceil(cur.toNumber() / 50) * 50 || 50;
                      handleQuickTender(nextRound);
                    }}
                    className="tactile-btn rounded-md border border-line bg-secondary/50 px-2 py-1 pointer-coarse:min-h-11 pointer-coarse:flex-1 whitespace-nowrap text-xs font-bold text-muted-foreground hover:text-foreground transition"
                  >
                    لأقرب 50
                  </button>
                </div>

                {/* Tactile Virtual Numpad for Touch Terminals (setting enable_quick_numpad) */}
                {settings.enableQuickNumpad && (
                <div className="grid grid-cols-3 gap-1.5 pt-2 max-w-[280px] mx-auto">
                  {["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "DEL"].map((key) => (
                    <button
                      key={key}
                      type="button"
                      onClick={() => handleNumpadPress(key)}
                      className="tactile-btn flex h-11 items-center justify-center rounded-xl border border-line bg-secondary/50 font-mono text-base font-bold hover:bg-primary/10 hover:border-primary/40 active:scale-95 transition-all shadow-xs"
                    >
                      {key === "DEL" ? "⌫" : key}
                    </button>
                  ))}
                </div>
                )}
              </div>
              )}

              {/* Live Change / Remaining Calculator Badge */}
              <div className="rounded-xl border border-line bg-secondary/30 p-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold text-muted-foreground">حالة السداد:</span>
                  {payment.unread ? (
                    <span className="font-bold text-destructive-ink">{t("في مبلغ مش مفهوم")}</span>
                  ) : settled.extra.gt(0) ? (
                    <span className="font-bold text-destructive-ink">{tf("المدفوع بغير النقد أكبر من المطلوب بـ {gap} ج.م", { gap: money(settled.extra) })}</span>
                  ) : settled.short.gt(0) || payment.needsShift ? (
                    <span className="inline-flex items-center gap-1 font-bold text-warning-ink font-mono">
                      <span>المتبقي للدفع:</span>
                      <span className="num font-mono text-sm">{money(settled.short.gt(0) ? settled.short : payment.cash)} ج.م</span>
                    </span>
                  ) : settled.change.gt(0) ? (
                    <span className="inline-flex items-center gap-1 font-bold text-emerald-600 dark:text-emerald-400 font-mono">
                      <Check className="size-3.5" />
                      <span>الباقي للعميل:</span>
                      <span className="num font-mono text-sm">{money(settled.change)} ج.م</span>
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 font-bold text-emerald-600 dark:text-emerald-400">
                      <Check className="size-3.5" />
                      {settled.rounding.gt(0) ? tf("الفرق {gap} ج.م خصم تقريب", { gap: money(settled.rounding) })
                        : payment.wholeWallet ? tf("يُسجَّل كله على {wallet}", { wallet: wallets.data?.find((w) => w.id === payment.wholeWallet)?.name ?? "" })
                          : !cashInput && !split.length ? t("يُسجَّل المطلوب كله نقدًا") : "المبلغ مسدد بالتمام"}
                    </span>
                  )}
                </div>
              </div>

              {splitPanel}
            </div>
          )}

          {pharmacy && (
            <PrescriptionPanel fields={profile.data?.fields.sale ?? []} value={rx} onChange={setRx} needs={rxNeeds} />
          )}

          {/* Action triggers - Sticky pinned at bottom */}
          <div className="sticky -bottom-4 -mx-5 -mb-4 mt-2 flex flex-wrap gap-2 border-t border-border/80 bg-card/95 px-5 py-3.5 backdrop-blur shadow-lg">
            {checkout.isError && <div className="w-full"><ErrorBox message={(checkout.error as Error).message} /></div>}
            {!isCredit && !payment.unread && settled.short.gt(0) && (
              <div className="w-full space-y-2">
                <p role="status" className="text-xs font-bold text-warning-ink">{tf("المدفوع أقل من المطلوب بـ {gap} ج.م", { gap: money(settled.short) })}</p>
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" className="tactile-btn h-11 flex-1 font-bold" onClick={restOnCredit}>{t("سجّل الباقي آجل")}</Button>
                  {payment.gap && <Button variant="outline" className="tactile-btn h-11 flex-1 font-bold" disabled={payment.gapOver} onClick={() => { sound.click(); payment.takeGapOff(); }}>{t("اعمل الفرق خصم")}</Button>}
                </div>
                {payment.gapOver && <p className="text-xs text-muted-foreground">{tf("الخصم على الفاتورة أكبر من أقصى خصم لدورك ({max}%)", { max: maxDiscount })}</p>}
              </div>
            )}
            <Button
              className="tactile-btn flex-1 h-11 text-sm font-bold shadow-md"
              disabled={payBlocked}
              onClick={() => pay()}
            >
              {checkout.isPending ? <Spinner /> : <span>{settings.autoPrintReceipt ? "تأكيد وطباعة الفاتورة" : "تأكيد الفاتورة"}{keys ? " [F2]" : ""}</span>}
            </Button>
            <Button
              variant="outline"
              className="tactile-btn flex-initial h-11 px-4 text-xs font-medium"
              disabled={saveQuotation.isPending || checkout.isPending}
              onClick={() => saveQuotation.mutate()}
              title="عرض سعر — لا يخصم من المخزون"
            >
              {saveQuotation.isPending ? <Spinner /> : "عرض سعر"}
            </Button>
          </div>
          {saveQuotation.isError && <ErrorBox message={(saveQuotation.error as Error).message} />}
        </div>
      </Modal>

      {/* Confirm Clear Modal */}
      <ConfirmDialog
        open={confirmClear}
        onClose={() => setConfirmClear(false)}
        onConfirm={() => {
          sound.click();
          scans.drop();
          setCart([]);
          setSaleDiscount(null);
          setCustomerId("");
          setConfirmClear(false);
          toast("info", "تم تفريغ الفاتورة");
        }}
        title="تفريغ الفاتورة"
        message="هل أنت متأكد من تفريغ كافة أصناف الفاتورة الحالية؟ لا يمكن التراجع عن هذا الإجراء."
        confirmLabel={`تفريغ السلة${keys ? " [F9]" : ""}`}
      />

      {/* Resume Held Bills Modal */}
      <Modal open={resumeOpen} onClose={() => setResumeOpen(false)} title="الفواتير المعلقة">
        {!held.length ? (
          <div className="py-8 text-center text-xs text-muted-foreground">
            لا توجد فواتير معلقة حالياً
          </div>
        ) : (
          <div className="space-y-2">
            {held.map((b) => (
              <div key={b.id} className="precision-surface flex items-center justify-between rounded-xl p-3 text-xs">
                <div>
                  <p className="font-bold text-foreground">
                    {itemCount(b.cart.length, tf)} · {b.mode === "retail" ? "تجزئة" : "جملة"}
                  </p>
                  <p className="num text-[11px] text-muted-foreground mt-0.5 font-mono">
                    {formatTime(new Date(b.at))}
                  </p>
                </div>
                <div className="flex items-center gap-1.5">
                  <Button
                    variant="outline"
                    className="tactile-btn text-xs py-1 px-2.5"
                    onClick={() => {
                      sound.click();
                      setCart(b.cart);
                      setSaleDiscount(b.discount ?? null);
                      setMode(b.mode);
                      setRx(b.rx ?? {});
                      persistHeld(held.filter((x) => x.id !== b.id));
                      setResumeOpen(false);
                      toast("success", "تم استئناف الفاتورة المعلقة");
                    }}
                  >
                    <Play size={12} />
                    استئناف
                  </Button>
                  <button
                    onClick={() => {
                      sound.click();
                      persistHeld(held.filter((x) => x.id !== b.id));
                    }}
                    className="p-1 text-muted-foreground hover:text-destructive-ink"
                    aria-label="حذف الفاتورة المعلقة"
                  >
                    <X size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </Modal>

      {priceNow && (
        <PriceNow
          key={priceNow.product.id} name={priceNow.product.name}
          onPrice={(price) => { addToCart(priceNow.product, priceNow.qty, priceNow.available, price); setPriceNow(null); barcodeRef.current?.focus(); }}
          onClose={() => setPriceNow(null)}
        />
      )}
      <SavedSalesDialog open={queueOpen} onClose={() => setQueueOpen(false)} />

      {/* Saved on the device: the server gives the invoice its number later */}
      <UnfinishedSale
        sale={unfinished}
        onBack={(sale) => putBack(sale.bill as Bill, t("السلة فيها أصناف، فوُضعت البيعة المرفوضة في الفواتير المعلقة"))}
        onPrint={printReceipt}
      />

      <Modal open={!!savedSale} onClose={() => setSavedSale(null)} title={t("حُفظت الفاتورة على هذا الجهاز")}>
        <div className="space-y-4 py-2 text-center">
          <div className="mx-auto grid size-12 place-items-center rounded-full bg-primary/10 text-primary"><Check size={24} aria-hidden /></div>
          <p className="text-sm leading-6">{t("ستُرسل وحدها عند عودة الاتصال، وتأخذ رقمها وقتها. لا تسجّلها مرة أخرى.")}</p>
          <dl className="mx-auto grid max-w-xs grid-cols-2 gap-2 text-sm">
            <dt className="text-muted-foreground">{t("الإجمالي")}</dt><dd className="num font-mono font-bold">{money(savedSale?.total)}</dd>
            {D(savedSale?.change).gt(0) && <><dt className="text-muted-foreground">{t("الباقي للعميل")}</dt><dd className="num font-mono font-bold">{money(savedSale?.change)}</dd></>}
          </dl>
          <Button autoFocus className="tactile-btn h-11 px-8 font-bold" onClick={() => { setSavedSale(null); barcodeRef.current?.focus(); }}>{t("فاتورة جديدة")}</Button>
        </div>
      </Modal>

      {/* Open Shift Modal */}
      <Modal open={!!openShiftFor} onClose={() => setOpenShiftFor(null)} title="فتح وردية كاشير">
        <div className="flex flex-col gap-4">
          <p className="text-xs text-muted-foreground">الفرع / المخزن: <strong className="text-foreground">{openShiftFor?.name}</strong></p>
          <div>
            <label htmlFor="pos-opening" className="mb-1 block text-xs font-bold">العهدة النقدية الافتتاحية (ج.م)</label>
            <InputGroup className="h-10 bg-card border-line">
              <InputGroupInput
                type="text"
                inputMode="decimal"
                {...wrong("pos-opening", readMoney(initialAmount).unread ? UNREAD : null)}
                value={initialAmount}
                onChange={(e) => setInitialAmount(e.target.value)}
                className="num font-mono text-sm font-bold"
              />
              <InputGroupAddon>
                <span className="text-xs text-muted-foreground font-mono">ج.م</span>
              </InputGroupAddon>
            </InputGroup>
            <Under of="pos-opening" text={readMoney(initialAmount).unread ? UNREAD : null} />
            <OpeningCashSource left={leftInDrawer} />
          </div>
          {openShift.isError && <ErrorBox message={(openShift.error as Error).message} />}
          <Button className="tactile-btn w-full font-bold" disabled={openShift.isPending}
            onClick={() => { if (readMoney(initialAmount).unread) document.getElementById("pos-opening")?.focus(); else openShift.mutate(); }}>
            {openShift.isPending ? <Spinner /> : "تأكيد فتح الوردية والبدء"}
          </Button>
        </div>
      </Modal>

      {/* Success Receipt Modal with Auto Print Button */}
      <Modal open={!!saleDone} onClose={() => setSaleDone(null)} title="تم تسجيل البيع بنجاح ✓">
        <div className="space-y-4 text-center py-2">
          <div className="size-12 rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 grid place-items-center mx-auto">
            <Check size={24} />
          </div>
          <div>
            <p className="text-xs text-muted-foreground">رقم الفاتورة المسجلة</p>
            <p className="num font-mono text-2xl font-black text-foreground mt-0.5 tracking-tight">
              {saleDone?.invoice_number}
            </p>
            {typeof saleDone?.extra?.rx_number === "string" && (
              <p className="mt-1 text-xs text-muted-foreground">
                روشتة <span className="num font-mono font-bold text-foreground">{saleDone.extra.rx_number}</span>
              </p>
            )}
          </div>
          <div className="flex gap-2 justify-center pt-2">
            <Button
              className="tactile-btn font-bold px-6 shadow"
              onClick={() => saleDone && (saleDone.status === "quotation" ? printDocument(`/print/sale/${saleDone.id}`) : printReceipt(saleDone.id))}
            >
              <Printer size={16} /> {saleDone?.status === "quotation" ? "طباعة عرض السعر" : "طباعة الإيصال"}
            </Button>
            <Button variant="outline" className="tactile-btn" onClick={() => setSaleDone(null)}>
              فاتورة جديدة
            </Button>
          </div>
        </div>
      </Modal>

      {/* POS Thermal Hardware & Paper Config Modal */}
      <ThermalReceiptSettingsModal
        isOpen={hardwareModalOpen}
        onClose={() => setHardwareModalOpen(false)}
      />

      {/* Cashier Velocity Keyboard Shortcuts Cheat Sheet */}
      <PosKeyboardShortcutsModal
        isOpen={shortcutsModalOpen}
        onClose={() => setShortcutsModalOpen(false)}
      />
    </div>
  );
}
