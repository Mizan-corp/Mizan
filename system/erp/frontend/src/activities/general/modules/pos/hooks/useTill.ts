// Everything the till does, whatever it looks like: the cart, scanning and the keys, holding, paying, and a sale
// that survives a lost connection, a reload and a closed page. How it is shown is PosPage's.
import Decimal from "decimal.js";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { flushSync } from "react-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError, apiUrl, isUnreachable } from "@/lib/api";
import { printReceipt, receiptParams, receiptPath } from "@app/lib/documents";
import { D, money, qty as fq, writeWhen } from "@/lib/format";
import { useToast } from "@/components/ui";
import { ACCESS_KEY, useAccess } from "@app/lib/access";
import { useBarcodeReader } from "@app/lib/barcodeReader";
import { checkConnection, isReachable, noteConnection, REMEMBERED, remembered, useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { unitName } from "@app/lib/unitName";
import { nothingToSell, stockWords } from "@app/lib/unitWords";
import { type NewSale, newLocalId, NotKept, type QueuedSale } from "@app/lib/offline";
import { checkDeviceKeeps, checkout as recordAtTill, LOCAL_SHIFT, savedHere, savePendingShift, sendWaiting, told, useSaleQueue } from "@app/lib/saleSync";
import { useHasKeys } from "@/lib/keyboard";
import { sound } from "@/lib/sound";
import { useBranch } from "@app/components/AppShell";
import { useAfterScans } from "./useAfterScans";
import { useInTurn } from "./useInTurn";
import { useOpeningCash } from "./useOpeningCash";
import { usePayment } from "./usePayment";
import { useTemporaryReceipt } from "./useTemporaryReceipt";
import { discountControlId, WHOLE_SALE } from "../components/DiscountControl";
import { type MissedCode } from "../components/MissedCodes";
import { quantityFieldId } from "../components/QuantityField";
import { type Before, recordedBefore, type SaleResult } from "../alreadyRecorded";
import { AnswerLost } from "../answerLost";
import { useOpenCart } from "../openCart";
import { useBanks } from "../banks";
import { CASH, changeOf, type Choice } from "../paying";
import { prescriptionNeeds } from "@activities/pharmacy/variants/pos";
import { useUsedNumber } from "@activities/pharmacy/variants/pos/usedNumber";
import { useWorkspaceProfile, variantOf } from "@app/lib/workspace";
import { documentTaxes, sumTaxes, useVat, type TaxCode } from "@app/lib/vat";
import { useAuth } from "@/stores/auth";
import { useCurrentShift, useDiscountLimit, usePosSettings } from "../api";
import { availableQty, type Catalogue, freshCatalogue, keptCatalogue, offerFor, readCatalogue, refusal, scanKept, searchKept, shortOf, syncCatalogue, tillTime } from "../offlineTill";
import { type Sold, soldFrom } from "../temporaryReceipt";
import { useNoPrice } from "../noPrice";
import { firstCustomers, useCustomers } from "../customers";
import type { Payment, Saved } from "../components/PaymentPanel";
import {
  canOverridePrice, type Discount, discountOf, hasPrice, lineAmount, linePrice, overLimit, paymentGate, readQty, soldInFractions, splitScan, stepQty,
  tooMuch,
} from "../lib";
import { readMoney, UNREAD } from "../money";

interface Warehouse { id: string; name: string }
export interface Product {
  id: string; name: string; barcode: string | null; code: string | null; unit: string;
  retail_price: string; wholesale_price: string; image_url: string | null;
  kind?: string; price_from?: boolean;
  /** VAT code (ADR-014 D6); the rates come from /settings/vat. */
  tax_code?: TaxCode;
  /** What the branch can sell (from /products with warehouse_id); undefined when not known. */
  current_qty?: string | number | null;
  /** What the branch has beside that and can't sell. */
  expired_qty?: string | number | null; held_qty?: string | number | null; needs_date_qty?: string | number | null;
  /** How much of what it can sell has no expiry date written: it goes out last. */
  undated_qty?: string | number | null;
  /** Values of the activity's product fields (a drug's scientific name, prescription flags…). */
  extra?: Record<string, unknown>;
}
interface Wallet { id: string; name: string; type: string; warehouse_id?: string | null }
/** `price`: another price than the product's, typed by a user allowed to (POS setting
 * allow_price_override and sales:override_price); the server checks the same. */
/** `qty`: exact, as text (up to three decimals). */
interface PriceAsked { product: Product; qty: string; available?: string | null; line?: string; price?: string; has?: string }
export interface CartItem { product: Product; qty: string; discount?: Discount | null; price?: string }
/** The cart as it was paid: kept with the sale, to come back if the server refuses it after a reload. */
export interface Bill {
  cart: CartItem[]; mode: "retail" | "wholesale"; discount: Discount | null; isCredit: boolean; customerId: string; rx: Record<string, string>;
  /** The payment panel's: how it is being paid. */
  way?: Choice["way"];
}
/** `localId`: it went out as this sale and got no answer. */
export interface HeldBill { id: string; cart: CartItem[]; discount?: Discount | null; mode: "retail" | "wholesale"; customerId?: string; rx?: Record<string, string>; way?: Choice["way"]; at: string; localId?: string }

const SALE_TIMEOUT_MS = 12_000;

/** How a sale is paid, from the payment window or from the panel beside the cart: what the server is sent, what
 * goes in the drawer, and what is said after. `parts`: from the panel, each way and its amount. */
interface Paid { request: ReturnType<typeof usePayment>["request"]; due: Decimal; cash: Decimal; change: Decimal; owed: Decimal; customerId: string; parts?: Payment["parts"] }

function fromPanel(p: Payment, total: Decimal): Paid {
  const credit = D(p.onAccount).gt(0);
  const sum = (parts: Payment["parts"]) => parts.reduce((s, x) => s.plus(x.amount), D(0));
  const paid = sum(p.parts), back = changeOf(p.parts);
  const one = !credit && p.parts.length === 1 ? p.parts[0] : null;
  return {
    due: credit ? total : total.minus(p.rounding), change: back, owed: D(p.onAccount), parts: p.parts,
    cash: sum(p.parts.filter((x) => x.method === "cash")), customerId: p.customerId ?? "",
    request: {
      is_credit: credit, payment_method: credit ? "credit" : one?.method ?? "cash", wallet_id: one?.wallet_id ?? null, safe_id: one?.safe_id ?? null,
      paid_amount: paid.plus(back).toFixed(2),
      payments: one || !p.parts.length ? undefined : [
        ...p.parts.map((x) => ({ method: x.method, amount: x.amount, wallet_id: x.wallet_id, safe_id: x.safe_id })),
        ...(credit ? [{ method: "credit", amount: p.onAccount, wallet_id: undefined, safe_id: undefined }] : []),
      ],
    },
  };
}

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

/** `panel`: paying is a PaymentPanel's, always there beside the cart. It has F2 and F3, and hands `save` how it was paid. */
export function useTill({ panel = false }: { panel?: boolean } = {}) {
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
  const [saleDone, setSaleDone] = useState<SaleResult & { before?: Before | null } | null>(null);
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
  const barcodeRef = useRef<HTMLInputElement>(null);
  const [confirmClear, setConfirmClear] = useState(false);
  const { toast } = useToast();
  const { t, tf, en } = useErpText();
  const can = useAuth((s) => s.can);
  const userId = useAuth((s) => s.user?.id);
  const reachable = useConnection((s) => s.reachable);
  const keys = useHasKeys();
  const saved = useSaleQueue();
  const [savedSale, setSavedSale] = useState<{ id: string; change: string; receipt: Sold } | null>(null);
  const printTemporary = useTemporaryReceipt();
  useEffect(() => { void checkDeviceKeeps(); }, []);
  const settings = usePosSettings();
  const override = canOverridePrice(settings, can);
  // The line whose price is being typed (price override).
  const [pricing, setPricing] = useState<string | null>(null);
  // A product nobody has priced, or a service that starts from its price: what it costs is written before it goes in the
  // cart, or (`line`) changed on its line. `has`: how many of it are in the cart already, at `price`.
  const [priceNow, showPriceNow] = useState<PriceAsked | null>(null);
  const asking = useRef<PriceAsked | null>(null); // the same, known before the screen is drawn again
  const setPriceNow = (next: PriceAsked | null) => { asking.current = next; showPriceNow(next); };
  const [servicesOpen, setServicesOpen] = useState(false);
  const noPrice = useNoPrice();
  // The activity's POS variant (ADR-006 phase 4): a pharmacy shows drug details and asks for the
  // prescription when the cart needs one.
  const profile = useWorkspaceProfile();
  const pharmacy = variantOf(profile.data, "pos") === "pharmacy";
  const [rx, setRx] = useState<Record<string, string>>({});
  const rxAsked = useUsedNumber();

  const { branchId, branchName, noBranch, warehouses, branchError, reloadBranches } = useBranch();
  const warehouseId = branchId ?? "";
  // The branch is still being read, here or from the server: a scan waits for it, as no product is anywhere else.
  const opening = !warehouseId && !noBranch && !branchError;
  const inTurn = useInTurn(!opening);

  const customers = useCustomers(panel || payOpen, [customerId, ...held.map((b) => b.customerId)]);
  const wallets = useQuery({ queryKey: ["pos-wallets"], queryFn: () => remembered<Wallet[]>("/wallets"), enabled: payOpen, ...REMEMBERED });
  const banks = useBanks(warehouseId, payOpen);
  /** Of a wallet or a bank account: for the cashier's eyes, never on the customer's paper. */
  const accountName = (id: string) => (wallets.data?.find((w) => w.id === id) ?? banks?.find((b) => b.id === id))?.name;

  // What the till needs to go on without a connection, kept fresh while there is one.
  const kept = useQuery({
    queryKey: ["till-kept", warehouseId],
    queryFn: async () => {
      const catalogue = isReachable() ? await syncCatalogue(warehouseId) : await keptCatalogue(warehouseId);
      // The shifts screen's code too: it is a tap away, and can't be fetched later.
      if (isReachable()) void Promise.allSettled([firstCustomers(), remembered("/wallets"), remembered("/safes"), import("../screens/ShiftsPage")]);
      return { at: catalogue?.at };
    },
    enabled: !!warehouseId,
    refetchInterval: 5 * 60_000,
    retry: false,
    ...REMEMBERED,
  });

  const shift = useCurrentShift(warehouseId);

  /** Asks the server; when it can't be reached, answers from the products kept on this device. */
  async function orFromDevice<T>(ask: () => Promise<T>, device: (c: Catalogue, queue: QueuedSale[]) => T): Promise<T> {
    if (isReachable()) {
      try {
        return await ask();
      } catch (e) {
        if (!isUnreachable(e)) throw e;
        noteConnection(false);
      }
    }
    const catalogue = await readCatalogue(warehouseId).catch(() => { throw new ApiError(0, t("لا يوجد اتصال، والجهاز لم يقرأ الأصناف المحفوظة عليه. جرّب مرة أخرى.")); });
    if (!catalogue) throw new ApiError(0, t("لا يوجد اتصال، ولم تُحفظ أصناف هذا الفرع على الجهاز بعد. تُحفظ أول مرة تفتح فيها نقطة البيع وأنت متصل."));
    return device(catalogue, await savedHere());
  }

  const lookFor = splitScan(asked).code; // «3*كابل»: the name after the quantity
  const products = useQuery({
    queryKey: ["pos-products", lookFor, warehouseId, reachable ? "server" : saved.waiting.length],
    queryFn: () => orFromDevice(
      () => api.get<{ items: Product[]; total: number }>("/products", {
        search: lookFor || undefined,
        warehouse_id: warehouseId || undefined,
        for_sale: "true",
        page: 1,
        page_size: 40,
        is_active: "true",
      }, { timeoutMs: 8000 }),
      (c, queue) => {
        const { items, total } = searchKept(c, lookFor);
        return { items: items.map((p) => ({ ...p, current_qty: availableQty(p, warehouseId, queue)?.toString() ?? null })), total };
      },
    ),
    enabled: !!warehouseId,
    ...REMEMBERED,
  });

  // What the shop sells that isn't goods, in a list of its own.
  const services = useQuery({
    queryKey: ["pos-services", warehouseId, reachable],
    queryFn: () => orFromDevice(
      async () => (await api.get<{ items: Product[] }>("/products", { kind: "service", warehouse_id: warehouseId, for_sale: "true", page: 1, page_size: 200 }, { timeoutMs: 8000 })).items,
      (c): Product[] => c.products.filter((p) => p.kind === "service").map((p) => ({ ...p, current_qty: null })),
    ),
    enabled: !!warehouseId,
    ...REMEMBERED,
  });
  const sellsServices = !!services.data?.some((p) => override || hasPrice(p, mode));

  const customer = customers.data?.find((c) => c.id === customerId) ?? null;
  const shiftMissing = shift.data === null;
  // Whether a sale can be paid now, and in cash: cash always needs the user's open shift here;
  // with require_active_shift on (the default) every sale does (the server's rule, SAL-3).
  const gate = paymentGate(shift.isSuccess ? !!shift.data : undefined, settings.requireActiveShift);
  // The trial or the plan ended: no sale is started. A shift still opens for sales this device has to send.
  const ended = !!useAccess()?.ended;
  const canOpenShift = can("shifts|shifts:own") && (!ended || saved.mine.length > 0);
  // With a panel the shift is opened where the paying is, for the branch the till is on.
  const { amount: initialAmount, setAmount: setInitialAmount, left: leftInDrawer } = useOpeningCash("pos-opening",
    panel ? (shiftMissing && canOpenShift ? warehouseId : null) : openShiftFor?.id);

  /** Going over the branch's stock, when it is known, plays a warning (#61). */
  function checkStock(p: Product, qty: Decimal, available?: string | number | null) {
    const stock = available ?? p.current_qty;
    if (stock == null || qty.lte(stock)) return true;
    if (panel) sound.warning(); // its line says it
    else toast("warning", D(stock).gt(0) || D(p.expired_qty).gt(0) || D(p.held_qty).gt(0)
      ? stockWords(D(stock), p.unit, p, en, p.name) : tf("«{name}» غير متوفر في مخزون هذا الفرع", { name: p.name }));
    return false;
  }

  function setQty(p: Product, qty: string) {
    if (checkStock(p, D(qty))) sound.click();
    setCart((c) => c.map((x) => (x.product.id === p.id ? { ...x, qty } : x)));
  }

  /** Adds a product, or says why not (false); `qty` is 1, a quantity typed before the code, or a weight from a scale label. */
  function addToCart(p: Product, qty = "1", available?: string | null, price?: string): boolean {
    if (panel && saleDone?.before) { // it is read before the next sale takes its place
      sound.error();
      toast("warning", t("اقرا الأول اللي مكتوب عن البيعة اللي فاتت، ودوس «بيعة جديدة»."));
      return false;
    }
    const left = available ?? p.current_qty;
    if (nothingToSell(left, p)) {
      const why = stockWords(D(left), p.unit, p, en, p.name);
      const error = tf(D(p.needs_date_qty).gt(0) ? "{why}. ما اتضافش للفاتورة. اكتبهم من صفحة الصيدلية، «التشغيلات والصلاحية»." : "{why}. ما اتضافش للفاتورة.", { why });
      miss({ code: p.name, why: "unsold", error, product: p });
      return false;
    }
    const line = cart.find((x) => x.product.id === p.id);
    if (!price && !(line ? unitPrice(line).gt(0) : hasPrice(p, mode))) {
      sound.error();
      if (override) { notPriced(asking.current); setPriceNow({ product: p, qty, available }); }
      else toast("warning", noPrice.unpriced(p.name));
      return false;
    }
    if (!price && p.price_from) { // each time: a product is one line, so the second of it would be sold at the first one's price
      sound.click();
      notPriced(asking.current);
      setPriceNow({ product: p, qty, available, ...(line && { price: unitPrice(line).toString(), has: line.qty }) });
      return false;
    }
    const inCart = line?.qty ?? "0";
    if (checkStock(p, D(inCart).plus(qty), available)) sound.scan();
    setSelectedId(p.id);
    // The next customer's first item puts what the last sale said away.
    if (panel) { setSaleDone(null); setSavedSale(null); }
    setCart((c) => {
      const i = c.findIndex((x) => x.product.id === p.id);
      if (i >= 0) {
        const next = [...c];
        next[i] = { ...next[i], qty: D(next[i].qty).plus(qty).toString(), ...(price && { price }) };
        return next;
      }
      return [...c, { product: available == null ? p : { ...p, current_qty: available }, qty, ...(price && { price }) }];
    });
    return true;
  }

  /** Changes the price of a line whose service starts from its own. */
  const askPrice = (i: CartItem) => setPriceNow({ product: i.product, qty: i.qty, line: i.product.id, price: unitPrice(i).toString() });

  /** The price asked for: what is being added goes in the cart at it, or its line takes it. */
  function givePrice(price: string) {
    if (!priceNow) return;
    const { product, qty, available, line } = priceNow;
    if (line) setCart((c) => c.map((x) => (x.product.id === line ? { ...x, price } : x)));
    else addToCart(product, qty, available, price);
    setPriceNow(null);
  }

  /** A barcode, or (retail) a weighing-scale label with the weight in it; null when no product has it. */
  function lookUp(code: string) {
    return orFromDevice<{ product: Product; qty: string; available: string | null } | null>(
      () => api.get(`/pos/scan/${encodeURIComponent(code)}`, { warehouse_id: warehouseId || undefined }, { timeoutMs: 5000 }),
      (c, queue) => {
        const hit = scanKept(c, code);
        return hit && { ...hit, available: availableQty(hit.product, warehouseId, queue)?.toString() ?? null };
      },
    ).catch((e) => { if (e instanceof ApiError && e.status === 404) return null; throw e; });
  }

  /** What added nothing stays on the screen until it is read. */
  function miss(missedCode: MissedCode) {
    sound.error();
    setMissed((m) => [...m.filter((x) => x.code !== missedCode.code), missedCode]);
  }

  /** What was waiting for its price isn't in the sale: a scan closed its window, or another product took it. A line being given
   * another price is in the sale already. */
  function notPriced(asked: PriceAsked | null) {
    if (asked && !asked.line) miss({ code: asked.product.name, why: "unsold", error: tf("«{name}» ما اتضافش للفاتورة: كان مستني سعره.", { name: asked.product.name }), product: asked.product });
  }

  /** Adds a product with the quantity typed before its code or name, if it is one it is sold in. False when it added
   * nothing. `code`: the barcode it was found by; none when it was picked by name. */
  function addTimes(p: Product, times: string | null, { code, otherwise = "1", available }: { code?: string; otherwise?: string; available?: string | null } = {}): boolean {
    const read = times === null ? { qty: otherwise } : readQty(times, inFractions(p));
    if (!code) setMissed((m) => m.filter((x) => x.product?.id !== p.id));
    if ("qty" in read) return addToCart(p, read.qty, available);
    if (read.issue === "two") {
      miss({ code: code ?? p.name, why: "two", of: { typed: times!.trim(), name: p.name, unit: p.unit }, ...(!code && { product: p }) });
      return false;
    }
    sound.error();
    toast("warning", read.issue === "whole"
      ? tf("«{name}» يُباع بالعدد الصحيح (وحدته «{unit}»)", { name: p.name, unit: unitName(p.unit, en, 1) })
      : t("اكتب كمية أكبر من صفر، بثلاث خانات عشرية على الأكثر"));
    return false;
  }

  /** «1,500» answered: 1.5 or 1500 of what was scanned or picked. */
  function answerMissed(code: string, qty: string) {
    const picked = missed.find((x) => x.code === code)?.product;
    if (!picked) scanBarcode(`${qty}*${code}`);
    else if (!busyPaying()) addTimes(picked, qty);
  }

  /** Nothing is added to a sale while it is being recorded, and the cashier is told so. */
  function busyPaying(): boolean {
    if (!paying) return false;
    sound.error();
    setSearch("");
    toast("warning", t("استنى البيعة تتسجّل، وبعدين امسح."));
    return true;
  }

  /** One of the products found by name. */
  function pick(p: Product) {
    if (busyPaying()) return;
    const { times } = splitScan(search);
    setSearch("");
    if (keys) barcodeRef.current?.focus();
    addTimes(p, times);
  }

  /** The one the new till's list is on, for the text in the box: Enter takes it when no code is that text. `moved`: by hand. */
  const offered = useRef<{ product: Product; moved: boolean } | null>(null);
  // A name whose Enter came before its products did: the list takes the first when they are here.
  const [entered, setEntered] = useState<string | null>(null);

  const scanBarcode = (typed: string, sure?: boolean, last?: string, putBack?: () => void) => { void scans.scanning((dropped) => addScanned(dropped, typed, sure, last, putBack)); };

  interface Scanned { typed: string; times: string | null; code: string; sure: boolean; behind?: string; listed?: Product; putBack?: () => void }

  /** False when it added nothing. */
  async function addScanned(dropped: () => boolean, typed: string, sure = true, last?: string, putBack?: () => void): Promise<boolean> {
    const { times, code } = splitScan(typed);
    if (!code) return false;
    const listed = offered.current?.product;
    // Now, not when the answer comes: the next code may be half typed by then.
    setSearch("");
    barcodeRef.current?.focus();
    return inTurn(() => answer.current(dropped, { typed, times, code, sure, behind: last === code ? undefined : last, listed, putBack }));
  }

  // One that waited is answered by the till as it is by then, with its branch.
  const answer = useRef(answerScan);
  answer.current = answerScan;
  async function answerScan(dropped: () => boolean, { typed, times, code, sure, behind, listed, putBack }: Scanned): Promise<boolean> {
    if (dropped()) return false;
    try {
      const whole = await lookUp(code), r = whole ?? (behind ? await lookUp(behind) : null);
      if (dropped()) return false;
      if (r && !whole) putBack?.();
      if (!r) {
        // The list was on a product for this text. Digits are never a name: they may be a part of a barcode.
        if (listed && !behind && /\D/.test(code)) return addTimes(listed, times);
        // A name and Enter: not a scan. It goes back, with the products it found.
        if (/[^!-~]|^\D+$/.test(code) && !behind) {
          if (!panel) sound.error();
          if (!barcodeRef.current?.value) {
            setSearch(typed);
            if (panel) setEntered(typed);
          }
        } else miss({ code: behind ?? code, why: sure ? "unknown" : "cut" });
        return false;
      }
      const read = whole ? code : behind!;
      setMissed((m) => m.filter((x) => !x.code.includes(read) && !(x.why === "cut" && read.includes(x.code))));
      return addTimes(r.product, times, { code: read, otherwise: D(r.qty).gt(0) ? D(r.qty).toString() : "1", available: r.available });
    } catch (e) {
      if (!dropped()) miss({ code: behind ?? code, why: "error", error: (e as Error).message });
    }
    return false;
  }

  function clearCart() {
    if (paying) return void sound.error();
    scans.drop();
    setCart([]);
    setSaleDiscount(null);
    setCustomerId("");
    setConfirmClear(false);
  }

  // The new till on a phone: a line being changed (its product), the discount on the sale, or the menu.
  const [sheet, setSheet] = useState<string | null>(null);
  const [queueOpen, setQueueOpen] = useState(false);
  // One this till is recording or has just told of isn't unfinished.
  const [paying, setPaying] = useState(false);
  const unfinished = paying || savedSale || saleDone ? undefined : saved.unfinished[0];
  const [moreOpen, setMoreOpen] = useState(false);
  const [hardwareModalOpen, setHardwareModalOpen] = useState(false);
  const [shortcutsModalOpen, setShortcutsModalOpen] = useState(false);

  const scannable = !ended && (panel || !payOpen) && !moreOpen && !resumeOpen && !confirmClear && !hardwareModalOpen && !shortcutsModalOpen && (panel || !savedSale) && !queueOpen && !unfinished && !rxAsked.used;
  useBarcodeReader((code, sure, last, putBack) => {
    if (priceNow) { // as it was when the scan came: its window may have been closed for the code by now
      notPriced(priceNow);
      setPriceNow(null);
    }
    if (busyPaying()) return;
    if (offered.current?.moved) pick(offered.current.product);
    else scanBarcode(code, sure, last, putBack);
  }, { box: barcodeRef, enabled: scannable, onLost: panel ? () => {
    if (ended || unfinished) return; // both say what to do
    sound.error();
    toast("warning", t("اللي اتمسح ما اتضافش. اقفل النافذة المفتوحة، وامسحه تاني."));
  } : undefined });

  const rxNeeds = pharmacy ? prescriptionNeeds(cart.map((i) => i.product)) : { rx: [], controlled: [], required: [] };
  const rxMissing = rxNeeds.required.some((k) => !rx[k]?.trim());
  // One patient's prescription is never the next one's, however the cart was emptied.
  useEffect(() => { if (!cart.length) { setRx({}); rxAsked.forget(); } }, [cart.length]);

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

  const payment = usePayment({ total, sums, discount: saleDiscount, setDiscount: setSaleDiscount, maxDiscount, cashAllowed: gate.cashAllowed, customerId, banks });
  const { isCredit, setIsCredit, cashInput, setCashInput, split, setSplit, onCredit, settled } = payment;
  // «آجل» is kept for this cart while its payment window is closed, and never for the next one.
  // The panel's: how this cart is being paid, and what the total was then. None until something is chosen.
  const [paidBy, setPaidBy] = useState<{ choice: Choice; total: string } | null>(null);
  const paidFrom = (way?: Choice["way"]) => setPaidBy(way ? { choice: { ...CASH, way }, total: "" } : null);
  useEffect(() => { if (!cart.length) { setIsCredit(false); setPaidBy(null); } }, [cart.length, setIsCredit]);

  const cashIssue = readMoney(cashInput).unread ? UNREAD : null;

  function persistHeld(bills: HeldBill[]) {
    setHeld(bills);
    localStorage.setItem(HELD_KEY, JSON.stringify(bills));
  }

  // One bill after another: what was typed to pay one isn't the next one's.
  const [billNo, setBillNo] = useState(0);
  useEffect(() => { if (!cart.length) setBillNo((n) => n + 1); }, [!cart.length]);

  const toHold = ({ cart, discount, mode, customerId, rx, way }: Bill, localId?: string | null): HeldBill => (
    { id: String(Date.now()), cart, discount, mode, customerId, rx, way, at: new Date().toISOString(), localId: localId ?? undefined });

  /** Brings a held bill back; one that is open takes its place among the held. */
  function resume(b: HeldBill) {
    if (paying) return void sound.error();
    sound.click();
    const rest = held.filter((x) => x.id !== b.id);
    persistHeld(cart.length ? [...rest, toHold(bill, sentRef.current)] : rest);
    broughtBackAs.current = b.localId ?? null;
    sentRef.current = null; // that was the cart it takes the place of
    setCart(b.cart);
    setSaleDiscount(b.discount ?? null);
    setMode(b.mode);
    setCustomerId(b.customerId ?? "");
    setRx(b.rx ?? {});
    paidFrom(b.way);
    setBillNo((n) => n + 1);
    setResumeOpen(false);
    if (panel) { setSaleDone(null); setSavedSale(null); }
  }

  function handleHoldBill() {
    if (!cart.length) return;
    if (paying) return void sound.error(); // it would be sold, and still here to be sold again
    sound.hold();
    persistHeld([...held, toHold(bill, sentRef.current)]);
    setCart([]);
    setSaleDiscount(null);
    setCustomerId(""); // the next cart is someone else's
    if (!panel) toast("info", "تم تعليق الفاتورة بنجاح");
  }

  /** What the server would refuse is said before the customer pays. */
  const refusedNow = () => noPrice.inCart(cart, mode, override) ?? discountIssue() ?? tooFew();
  function sellable(): boolean {
    const why = refusedNow();
    if (!why) return true;
    sound.error();
    if (short && why === tooFew()) setSelectedId(short.id);
    toast("warning", why);
    return false;
  }

  // More on a line than this seller may sell here: said before the money is taken, by the server's own rule and stock. That is
  // asked about again first, for another till may have sold some, or a delivery come in.
  const over = cart.filter((i) => i.product.current_qty != null && D(i.qty).gt(i.product.current_qty));
  const shortage = useQuery({
    queryKey: ["till-short", warehouseId, reachable, saved.mine.length, over.map((i) => [i.product.id, i.qty])],
    queryFn: async () => shortOf(await freshCatalogue(warehouseId), over, saved.mine),
    enabled: !!warehouseId && !!over.length,
    placeholderData: keepPreviousData,
    networkMode: "always",
    retry: false,
  });
  const short = over.some((i) => i.product.id === shortage.data?.id) ? shortage.data! : null;
  const tooFew = (of = short): string | null => of && (of.left.gt(0)
    ? tf("«{name}» المتاح منه {n} بس. عدّله الأول.", { name: of.name, n: fq(of.left) })
    : tf("«{name}» خلصان من الفرع ده. شيله الأول.", { name: of.name }));

  /** A discount can pass the role's maximum later (a smaller quantity, a role changed): said before paying. */
  function discountIssue(): string | null {
    // Taken when it fitted, and the quantity, the price or the cart got smaller since.
    const line = cart.find((i) => tooMuch(i.discount, lineAmount(i, mode, override)));
    if (line) return tf("خصم «{name}» بقى أكبر من تمنه. عدّله الأول.", { name: line.product.name });
    if (tooMuch(saleDiscount, sums.goods)) return t("الخصم بقى أكبر من الفاتورة كلها. عدّله الأول.");
    const over = sums.off.gt(0) ? overLimit(sums.lines, sums.whole, maxDiscount) : null;
    return over && (over.name
      ? tf("خصم «{name}» أكبر من أقصى خصم لدورك ({max}%)", { name: over.name, max: maxDiscount })
      : tf("الخصم على الفاتورة أكبر من أقصى خصم لدورك ({max}%)", { max: maxDiscount }));
  }

  function restOnCredit() {
    sound.click();
    payment.restOnCredit();
    requestAnimationFrame(() => document.getElementById("pos-credit-customer")?.focus());
  }

  const scans = useAfterScans((next: { credit: boolean } | { cash: number | "all" } | { go: () => void } | "hold") => {
    if (next === "hold") handleHoldBill();
    else if ("go" in next) next.go(); // the new till's payment
    else if ("credit" in next) openPaymentModal(next.credit);
    else if (sellable()) {
      payment.payBy(false); // the whole of it, until an amount is typed
      if (next.cash === "all") sound.click();
      else handleQuickTender(next.cash);
      setPayOpen(true);
    }
  });

  /** Pays or holds. What is being typed in the cart is kept first, and a price or a discount that can't be taken stops it. */
  function start(next: Parameters<typeof scans.after>[0]) {
    if (priceNow) { sound.error(); return; } // a price is being asked for
    const field = document.activeElement as HTMLElement | null;
    if (field?.dataset.cartNumber === "true") flushSync(() => field.blur());
    const refused = document.querySelector<HTMLElement>("[data-cart-number=true][aria-invalid=true]");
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

  const dialogOpen = payOpen || servicesOpen || !!sheet || moreOpen || resumeOpen || confirmClear || hardwareModalOpen || shortcutsModalOpen || queueOpen || !!unfinished || !!priceNow || !!rxAsked.used
    || (!panel && (!!savedSale || !!saleDone));

  // Keyboard navigation & hardware hotkeys. In place as soon as the cart is on screen: an effect that runs
  // after it would let F2 right behind a scan act on the cart from before.
  useLayoutEffect(() => {
    function onKey(e: KeyboardEvent) {
      // While a sale is being recorded, or one is waiting to be read about, nothing changes under it.
      if (paying || checkout.isPending || unfinished) {
        if (/^F([1-46-9]|10)$/.test(e.key)) e.preventDefault();
        return;
      }
      if (ended) return;
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA";
      // Cart keys work from the (empty) scan box too, so the cashier never has to leave it;
      // a scan or a typed search is never taken over.
      const scanBoxEmpty = e.target === barcodeRef.current && !barcodeRef.current?.value;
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
          // Beside the panel the newest line is on top.
          const next = Math.min(cart.length - 1, Math.max(0, sel + ((e.key === "ArrowDown") !== panel ? 1 : -1)));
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
      } else if (panel && (e.key === "F2" || e.key === "F3")) {
        return; // the panel's own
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
        if (cart.length || scans.lookingUp()) {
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
          toast("info", t("لا توجد فاتورة سابقة في هذه الجلسة لإعادة طباعتها"));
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
        if (sheet) setSheet(null);
        else if (moreOpen) setMoreOpen(false);
        else if (hardwareModalOpen) setHardwareModalOpen(false);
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

  // One id per sale being checked out: kept while the same cart is retried (a double click), new once the cart
  // changes or the sale is done.
  const localIdRef = useRef<string | null>(null);
  const broughtBackAs = useRef<string | null>(null);
  // The id a sale went out with from a device that can't keep it, and got no answer. The server may have it, so the
  // cart is paid under this id whatever changes in it: another one could record it twice.
  const sentRef = useRef<string | null>(null);
  useEffect(() => {
    if (sentRef.current && !broughtBackAs.current && cart.length) return;
    localIdRef.current = sentRef.current = broughtBackAs.current;
    broughtBackAs.current = null;
  }, [cart, mode, customerId, isCredit, saleDiscount]);

  const inWindow: Paid = { request: payment.request, due: payment.due, cash: payment.cash, change: payment.change, owed: isCredit ? onCredit.owed : D(0), customerId };

  const body = (paid: Paid, soldAt?: string) => {
    if (!localIdRef.current) localIdRef.current = newLocalId();
    return buildSaleBody({
      warehouseId, shiftId: shift.data && shift.data.id !== LOCAL_SHIFT ? shift.data.id : null, mode, customerId: paid.customerId, cart,
      payment: paid.request, extra: rxNeeds.rx.length ? rx : undefined,
      localId: localIdRef.current, overridePrice: override, wholeDiscount: sums.whole, soldAt,
    });
  };

  function clearSale() {
    localIdRef.current = sentRef.current = null;
    setSaleDiscount(null);
    setCart([]); setPayOpen(false); setSheet(null); payment.clear();
    setCustomerId(""); setRx({});
  }

  /** What the server would refuse, by the last sync: said now, as the sale can't be asked about. */
  function refuseHere(catalogue: Awaited<ReturnType<typeof keptCatalogue>>, payload: ReturnType<typeof body>, paid: Paid) {
    const customer = customers.data?.find((c) => c.id === paid.customerId);
    const short = refusal(catalogue, cart, saved.mine, payload);
    if (short) throw new ApiError(400, tf("المخزون غير كافي لـ {name} (حسب آخر مزامنة: {available})", short));
    const owed = saved.waiting.filter((x) => x.payload.is_credit && x.payload.customer_id === paid.customerId)
      .reduce((sum, x) => sum.plus(D(x.summary?.total)).minus(D(x.summary?.cash)), D(customer?.balance));
    if (paid.owed.gt(0) && customer?.credit_limit && owed.plus(paid.owed).gt(customer.credit_limit)) {
      throw new ApiError(400, tf("تجاوز حد الائتمان للعميل حسب آخر مزامنة (الحد: {limit})", { limit: money(customer.credit_limit) }));
    }
  }

  /** The cart and its payment as a temporary receipt tells them. */
  const receiptNow = (at: string, paid: Paid): Sold => soldFrom({
    at, seller: useAuth.getState().user?.full_name, branch: branchName ?? undefined, customer: customers.data?.find((c) => c.id === paid.customerId)?.name, sums,
    payment: paid.parts ? { due: paid.due, cash: paid.cash, isCredit: paid.owed.gt(0), onCredit: paid, request: { wallet_id: null, payments: paid.parts } } : payment,
    lines: cart.map((i, n) => ({ name: i.product.name, qty: String(i.qty), unit: i.product.unit ?? "", price: unitPrice(i).toFixed(2), less: sums.lines[n].off.toFixed(2) })),
  });

  /** The sale as the device keeps it: with the last sync's prices, and the cart. */
  function toKeep(payload: ReturnType<typeof body>, catalogue: Awaited<ReturnType<typeof keptCatalogue>>, paid: Paid): NewSale {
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
        total: paid.due.toFixed(2), cash: paid.cash.toFixed(2), customer: customers.data?.find((c) => c.id === paid.customerId)?.name ?? null,
        lines: cart.map((i) => ({ name: i.product.name, qty: i.qty, unit: i.product.unit })),
      },
      receipt: receiptNow(tillTime(catalogue), paid),
      bill,
    };
  }

  const checkout = useMutation({
    networkMode: "always",
    onMutate: () => setPaying(true),
    mutationFn: async (given: Payment | undefined): Promise<{ id: string; sale: SaleResult; before: Before | null } | { id: string; saved: { change: string; receipt: Sold } }> => {
      const paid = given ? fromPanel(given, total) : inWindow;
      const catalogue = await keptCatalogue(warehouseId);
      const payload = body(paid, tillTime(catalogue)); // without `given.buyer`: the server doesn't read it yet
      const online = isReachable();
      if (!online) refuseHere(catalogue, payload, paid);
      beingPaid(payload.local_id);
      const done = await recordAtTill(toKeep(payload, catalogue, paid), online, () => api.post<SaleResult>("/sales", payload, { timeoutMs: SALE_TIMEOUT_MS }))
        .catch((e) => {
          if (!(e instanceof NotKept)) throw e;
          if (e.sent) sentRef.current = payload.local_id;
          void checkConnection();
          throw sentRef.current === payload.local_id ? new AnswerLost()
            : new ApiError(0, t("تعذر حفظ الفاتورة على هذا الجهاز. لا تسلّم البضاعة قبل عودة الاتصال، أو سجّل البيع على ورق."));
        });
      if ("recorded" in done) return { id: done.id, sale: done.recorded, before: recordedBefore(payload, paid.due, done.recorded) };
      if (isUnreachable(done.why)) { noteConnection(false); void checkConnection(); }
      else if (done.why instanceof ApiError && done.why.status === 401) toast("warning", t("انتهت الجلسة. الفاتورة محفوظة على الجهاز، وتُرسل بعد دخولك من جديد."));
      else if (done.why) toast("warning", tf("لم يتأكد تسجيلها، وستُرسل من جديد: {why}", { why: (done.why as Error).message }));
      void navigator.storage?.persist?.().catch(() => undefined);
      return { id: done.id, saved: { change: paid.change.toFixed(2), receipt: receiptNow(tillTime(catalogue), paid) } };
    },
    onSuccess: (r) => {
      const before = "sale" in r ? r.before : null;
      if (before) sound.error(); else sound.success();
      const names = new Map(cart.map((i) => [i.product.id, i.product.name]));
      clearSale();
      shownRef.current = r.id;
      if ("saved" in r) {
        setSavedSale({ id: r.id, ...r.saved });
        return;
      }
      setSaleDone({ ...r.sale, before: before && { ...before, missing: before.missing.map((id) => names.get(id) ?? "") } });
      setLastSale(r.sale);
      if (!before && !panel) toast("success", `تم البيع — فاتورة ${r.sale.invoice_number}`);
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

  const bill: Bill = { cart, mode, discount: saleDiscount, isCredit: panel ? paidBy?.choice.way === "credit" : isCredit, customerId, rx, way: paidBy?.choice.way };
  /** Puts a cart back where it was, or with the held bills if there is another one (`why`). */
  function putBack(back: Bill, why: string, localId?: string) {
    if (cart.length) {
      persistHeld([...held, toHold(back, localId)]);
      toast("info", why);
      return;
    }
    setCart(back.cart); setMode(back.mode); setSaleDiscount(back.discount);
    setIsCredit(back.isCredit); setCustomerId(back.customerId); setRx(back.rx);
    paidFrom(back.way ?? (back.isCredit ? "credit" : undefined)); setBillNo((n) => n + 1); // the panel starts from it
  }
  const beingPaid = useOpenCart(userId, bill, cart.length > 0, ({ bill: open, localId }) => {
    if (!cart.length) broughtBackAs.current = localId ?? null;
    putBack(open, t("السلة المفتوحة في نافذة أُغلقت وُضعت في الفواتير المعلقة"), localId);
  }, () => sentRef.current);

  const payBlocked = paying || checkout.isPending || rxMissing || payment.blocked;

  /** False when the cashier corrects the prescription's number instead: he is back in its box. The till is busy till he says. */
  async function numberStands(): Promise<boolean> {
    // Sent once already, it may be its own number that is found.
    if (!rxNeeds.rx.length || !rx.rx_number?.trim() || sentRef.current || !isReachable()) return true;
    setPaying(true);
    const goOn = await rxAsked.goesOn(rx);
    if (goOn) return true;
    setPaying(false);
    setTimeout(() => document.getElementById("rx-rx_number")?.focus(), 0); // once the window has given the focus back
    return false;
  }

  /** Completes the sale; with auto_print_receipt on, the receipt opens in a tab made now (inside
   * the click or the key press, so the browser allows it) and filled once the sale is recorded. */
  function record(given?: Payment) {
    const win = settings.autoPrintReceipt ? window.open("about:blank", "_blank") : null;
    return checkout.mutateAsync(given, {
      onSuccess: async (r) => {
        if ("saved" in r) {
          if (win && printTemporary) printTemporary(r.id, r.saved.receipt, win);
          else win?.close();
          return;
        }
        // Not printed by itself either when it isn't what was confirmed: the cashier reads that first.
        if (r.before) { win?.close(); return; }
        if (!settings.autoPrintReceipt) return;
        if (!win) {
          toast("warning", t("تعذر فتح الطباعة التلقائية — اسمح للمتصفح بفتح النوافذ ثم اطبع من زر الطباعة"));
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

  function pay() {
    if (!sellable()) return;
    void (async () => { if (await numberStands()) await record(); })().catch(() => undefined); // said in the window
  }

  /** The panel's: what it throws, the panel says. */
  async function save(given: Payment): Promise<Saved> {
    const asked = over.length && shortage.isFetching ? (await shortage.refetch({ cancelRefetch: false })).data : null;
    const issue = refusedNow() ?? tooFew(asked ?? null);
    if (issue) { sound.error(); throw new Error(issue); }
    if (!(await numberStands())) throw new Error(t("صحّح رقم الروشتة، وبعدها أكّد الدفع."));
    const r = await record(given);
    return "saved" in r ? { waiting: true } : { id: r.sale.id, number: r.sale.invoice_number };
  }

  const saveQuotation = useMutation({
    mutationFn: () => api.post<SaleResult>("/sales/quotations", body(inWindow)),
    onSuccess: (r) => {
      sound.success();
      setSaleDone(r);
      setSaleDiscount(null);
      setCart([]); setPayOpen(false); payment.clear();
      setCustomerId("");
      if (!panel) toast("success", `تم حفظ عرض السعر ${r.invoice_number}`);
      qc.invalidateQueries({ queryKey: ["sales"] });
    },
    onError: () => {
      sound.error();
    },
  });

  const openShift = useMutation({
    networkMode: "always",
    mutationFn: async (at: Warehouse | void) => {
      const start = { warehouse_id: (at ?? openShiftFor!).id, initial_amount: (readMoney(initialAmount).amount ?? D(0)).toString() };
      if (isReachable()) {
        try {
          return await api.post("/shifts/open", start, { timeoutMs: SALE_TIMEOUT_MS });
        } catch (e) {
          if (!isUnreachable(e)) throw e;
          noteConnection(false);
        }
      }
      await savePendingShift({ ...start, at: tillTime(await keptCatalogue(start.warehouse_id)) });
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
      if (payment.filled) setCashInput("0.");
      else if (!cashInput.includes(".")) setCashInput((prev) => (prev ? prev + "." : "0."));
    } else {
      setCashInput((prev) => (prev === "0" || payment.filled ? val : prev + val)); // over what the till put there
    }
  }

  function handleQuickTender(amount: number) {
    sound.click();
    setCashInput(amount.toFixed(2));
  }

  return {
    search, setSearch, asked, missed, setMissed, answerMissed, cart, setCart, mode, setMode, saleDiscount, setSaleDiscount, maxDiscount, discounts, payOpen,
    setPayOpen, customerId, setCustomerId, saleDone, setSaleDone, lastSale, selectedId, setSelectedId, held, resumeOpen, setResumeOpen, openShiftFor,
    setOpenShiftFor, initialAmount, setInitialAmount, leftInDrawer, barcodeRef, confirmClear, setConfirmClear, toast, t, tf, can, reachable, keys, savedSale,
    setSavedSale, settings, override, pricing, setPricing, priceNow, setPriceNow, askPrice, givePrice, services, sellsServices, servicesOpen, setServicesOpen, profile, pharmacy, rx, setRx, rxAsked, branchName, noBranch, warehouses,
    branchError, reloadBranches, warehouseId, opening, customers, wallets, banks, accountName, kept, shift, products, customer, shiftMissing, gate, ended, canOpenShift, setQty,
    addToCart, scanBarcode, sellable, tooFew: tooFew(), queueOpen, setQueueOpen, unfinished, hardwareModalOpen, setHardwareModalOpen, shortcutsModalOpen, setShortcutsModalOpen,
    scannable, rxNeeds, inFractions, unitPrice, vat, sums, vatTotals, total, subtotalBeforeDiscount, totalDiscount, payment, isCredit, cashInput,
    setCashInput, split, setSplit, onCredit, settled, cashIssue, persistHeld, resume, restOnCredit, scans, start, editDiscount, checkout, putBack, payBlocked,
    pay, printTemporary, saveQuotation, openShift, creditWarning, handleNumpadPress, handleQuickTender,
    pick, save, clearCart, moreOpen, setMoreOpen, billNo, paidBy, setPaidBy, dialogOpen, rxMissing, paying, offered, entered, setEntered, sheet, setSheet,
  };
}

export type Till = ReturnType<typeof useTill>;
