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
import {
  Banknote, CalendarClock, Check, Minus, Package, Pause, Play, Plus, Printer, ScanBarcode, ShoppingCart, Trash2, TriangleAlert, X, Keyboard,
  Building2,
} from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ofBranch } from "@app/components/accounts";
import { printReceipt, printSale } from "@app/lib/documents";
import { D, formatTime, money, moneyEGP, qty as fq, signedMoney } from "@/lib/format";
import { Money } from "@/components/app/shared";
import { Button, ConfirmDialog, ErrorBox, Input, Modal, Select, Spinner } from "@/components/ui";
import { Stagger, StaggerItem } from "@/components/motion";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/kit/input-group";
import { Kbd } from "@/components/kit/kbd";
import { inCredit } from "@app/lib/customerBalance";
import { LOCAL_SHIFT } from "@app/lib/saleSync";
import { standsApart } from "@app/lib/unitWords";
import { sound } from "@/lib/sound";
import { ThermalReceiptSettingsModal } from "./components/ThermalReceiptSettingsModal";
import { DiscountControl, WHOLE_SALE } from "./components/DiscountControl";
import { MissedCodes } from "./components/MissedCodes";
import { SellingIn } from "@app/components/SellingIn";
import { NoBranch } from "./components/NoBranch";
import { SellingEnded } from "./components/SellingEnded";
import { AccountBalance } from "./components/AccountBalance";
import { AlreadyRecorded } from "./components/AlreadyRecorded";
import { MoreProducts, NoProducts } from "./components/NoProducts";
import { PriceField } from "./components/PriceField";
import { PriceNow } from "./components/PriceNow";
import { ServicesButton, ServicesPick } from "./components/ServicesPick";
import { QuantityField } from "./components/QuantityField";
import { CustomerPick } from "./components/CustomerPick";
import { Name } from "./components/Name";
import { ConnectionNotice, SavedSalesChips, SavedSalesDialog } from "./components/SavedSales";
import { OpeningCashSource } from "./components/OpeningCashSource";
import { Under, wrong } from "./components/Under";
import { UnfinishedSale } from "./components/UnfinishedSale";
import { PosKeyboardShortcutsModal } from "./components/PosKeyboardShortcutsModal";
import { DrugInfo, PrescriptionPanel, UndatedNote } from "@activities/pharmacy/variants/pos";
import { PAGE } from "./customers";
import { bankOf, CHEQUE_IN, goesToBank } from "./banks";
import { AddAccount } from "@app/components/AddAccount";
import { temporaryNumber } from "./temporaryReceipt";
import "./posStrings";
import { whyNot } from "./answerLost";
import { hasPrice, itemCount, listedPrice, priceChanged, stepQty, unitSaid } from "./lib";
import { readMoney, UNREAD } from "./money";
import { type Bill, useTill } from "./hooks/useTill";

export default function PosPage() {
  const till = useTill();
  const {
    search, setSearch, asked, missed, setMissed, cart, setCart, mode, setMode, saleDiscount, setSaleDiscount, maxDiscount, discounts, payOpen,
    setPayOpen, customerId, setCustomerId, saleDone, setSaleDone, lastSale, selectedId, setSelectedId, held, resumeOpen, setResumeOpen, openShiftFor,
    setOpenShiftFor, initialAmount, setInitialAmount, leftInDrawer, barcodeRef, confirmClear, setConfirmClear, toast, t, tf, can, reachable, keys, savedSale,
    setSavedSale, settings, override, pricing, setPricing, priceNow, setPriceNow, profile, pharmacy, rx, setRx, rxAsked, branchName, noBranch, warehouses,
    branchError, reloadBranches, warehouseId, customers, wallets, banks, accountName, kept, shift, products, customer, shiftMissing, gate, ended, canOpenShift, setQty,
    addToCart, scanBarcode, queueOpen, setQueueOpen, unfinished, hardwareModalOpen, setHardwareModalOpen, shortcutsModalOpen, setShortcutsModalOpen,
    scannable, rxNeeds, inFractions, unitPrice, vat, sums, vatTotals, total, subtotalBeforeDiscount, totalDiscount, payment, isCredit, cashInput,
    setCashInput, split, setSplit, onCredit, settled, cashIssue, persistHeld, resume, restOnCredit, scans, start, editDiscount, checkout, putBack, payBlocked,
    pay, printTemporary, saveQuotation, openShift, creditWarning, handleNumpadPress, handleQuickTender,
  } = till;

  if (noBranch) return <NoBranch title="نقطة البيع" />;
  const mine = ofBranch(wallets.data, warehouseId);

  // Payments by wallet, bank or cheque: with cash, or as a down payment brought along to a credit sale.
  const splitPanel = (
    <div className="rounded-xl border border-line bg-card p-3 space-y-2">
      <div className="flex items-center justify-between">
        <span className="text-xs font-bold">دفع عبر محفظة أو حساب بنكي</span>
        <button
          type="button"
          onClick={() => {
            sound.click();
            setSplit((s) => [...s, { method: "wallet", amount: payment.remaining.gt(0) ? payment.remaining.toFixed(2) : "", wallet_id: mine[0]?.id ?? "" }]);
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
            {mine.map((w) => <option key={w.id} value={w.id}>{w.name} ({w.type})</option>)}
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
              {mine.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </Select>
          )}

          {goesToBank(p.method) && !!banks?.length && (
            <Select
              className="w-auto text-xs"
              aria-label={t("الحساب البنكي")}
              value={bankOf(banks, p.safe_id)}
              onChange={(e) => setSplit((s) => s.map((x, j) => (j === i ? { ...x, safe_id: e.target.value } : x)))}
            >
              {banks.length > 1 && <option value="">{t("اختار الحساب البنكي")}</option>}
              {banks.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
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
          {goesToBank(p.method) && banks?.length === 0 && <div className="basis-full"><AddAccount kind="bank" branch={warehouseId} /></div>}
          {p.method === "wallet" && wallets.data && !mine.length && <div className="basis-full"><AddAccount kind="wallet" branch={warehouseId} /></div>}
          {p.method === "cheque" && bankOf(banks, p.safe_id) && <p className="basis-full text-xs text-muted-foreground">{tf(CHEQUE_IN, { name: accountName(bankOf(banks, p.safe_id)) ?? "" })}</p>}
        </div>
      ))}
    </div>
  );

  // The button that records the sale, and what asks for it to be pressed again, say the same.
  const confirmName = settings.autoPrintReceipt ? "تأكيد وطباعة الفاتورة" : "تأكيد الفاتورة";
  return (
    <div className="flex flex-col gap-3 pb-24 lg:pb-2">
      <SellingIn />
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
      {ended && <SellingEnded canClose={can("shifts|shifts:own") && !!shift.data && shift.data.id !== LOCAL_SHIFT} />}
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

              <ServicesButton till={till} className="h-10 pointer-coarse:h-12 rounded-lg border border-line bg-card px-3 text-xs font-bold hover:border-primary/60" />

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
          ) : (<>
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
                              {p.price_from && <span className="text-[10px] font-sans text-muted-foreground font-normal">{t("تبدأ من")} </span>}{money(currentPrice)} <span className="text-[10px] font-sans text-muted-foreground font-normal">ج.م</span>
                            </span>
                          ) : <span className="text-xs font-bold text-warning-ink">{t("من غير سعر")}</span>}
                          <span className="text-[10px] text-muted-foreground">{unitSaid(p)}</span>
                        </div>
                      </div>
                    </button>
                  </StaggerItem>
                );
              })}
            </Stagger>
            {asked && products.data!.total > products.data!.items.length && <MoreProducts className="py-3" />}
          </>)}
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
                          {pharmacy && <UndatedNote product={i.product} qty={i.qty} />}
                          <div className="flex flex-wrap items-center gap-x-2 gap-y-1 mt-0.5 font-mono text-[11px] text-muted-foreground">
                            {override && pricing === i.product.id ? (
                              <PriceField
                                name={i.product.name} value={price.toString()} onClose={() => setPricing(null)}
                                onPrice={(p) => setCart((c) => c.map((x, j) => (j === idx ? { ...x, price: p } : x)))}
                              />
                            ) : override || i.product.price_from ? (
                              <button
                                type="button"
                                onClick={(e) => { e.stopPropagation(); if (i.product.price_from) till.askPrice(i); else setPricing(i.product.id); }}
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
                                {i.product.price_from ? tf("بتبدأ من {price}", { price: money(listedPrice(i.product, mode)) }) : "سعر معدّل"}
                              </span>
                            )}
                            <span>×</span>
                            <span className="num font-bold text-foreground">{fq(i.qty)}</span>
                            <span className="font-sans">{standsApart(i.product.unit) && "× "}<bdi>{unitSaid(i.product)}</bdi></span>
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
                    <span className="num font-mono">{money(totalDiscount.neg())} ج.م</span>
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
                    <span className="num font-mono">{vat.data.prices_include_vat ? money(vatTotals.tax) : signedMoney("+", vatTotals.tax)} ج.م</span>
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
                {/* More than a list to run down holds: they are looked for by name or number. */}
                {(customers.data?.length ?? 0) < PAGE ? (
                  <Select id="pos-credit-customer" value={customerId} onChange={(e) => { sound.click(); setCustomerId(e.target.value); }}>
                    <option value="">— اختر العميل —</option>
                    {customers.data?.map((c) => (
                      <option key={c.id} value={c.id}>{c.name} ({inCredit(c.balance, tf) ?? tf("المديونية: {amount}", { amount: moneyEGP(c.balance) })})</option>
                    ))}
                  </Select>
                ) : customer ? (
                  <button type="button" onClick={() => { sound.click(); setCustomerId(""); }}
                    className="flex min-h-11 w-full items-center justify-between gap-3 rounded-lg border border-input bg-card px-3 py-2 text-start text-sm font-semibold hover:bg-muted/60">
                    <Name>{customer.name}</Name><span className="shrink-0 text-primary">{t("غيّر")}</span>
                  </button>
                ) : (
                  <div className="flex max-h-72 flex-col overflow-y-auto"><CustomerPick customers={customers.data} onRetry={() => customers.refetch()} picked={null} onPick={(c) => { sound.click(); setCustomerId(c?.id ?? ""); }} /></div>
                )}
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
                      onClick={() => { sound.click(); payment.fillCash(); }}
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
            <PrescriptionPanel fields={profile.data?.fields.sale ?? []} value={rx} onChange={setRx} needs={rxNeeds} asked={rxAsked} />
          )}

          {/* Action triggers - Sticky pinned at bottom */}
          <div className="sticky -bottom-4 -mx-5 -mb-4 mt-2 flex flex-wrap gap-2 border-t border-border/80 bg-card/95 px-5 py-3.5 backdrop-blur shadow-lg">
            {checkout.isError && <div className="w-full"><ErrorBox message={whyNot(checkout.error, confirmName, { tf })} /></div>}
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
              {checkout.isPending ? <Spinner /> : <span>{confirmName}{keys ? " [F2]" : ""}</span>}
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
                      resume(b);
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
          key={priceNow.product.id}
          till={{ priceNow, setPriceNow, givePrice: (price) => { till.givePrice(price); barcodeRef.current?.focus(); }, mode, override }}
        />
      )}
      <Modal open={till.servicesOpen} onClose={() => till.setServicesOpen(false)} title={t("الخدمات")}><ServicesPick till={till} /></Modal>
      <SavedSalesDialog open={queueOpen} onClose={() => setQueueOpen(false)} />

      {/* Saved on the device: the server gives the invoice its number later */}
      <UnfinishedSale
        sale={unfinished}
        onBack={(sale) => putBack(sale.bill as Bill, t("السلة فيها أصناف، فوُضعت البيعة المرفوضة في الفواتير المعلقة"))}
        onPrint={printReceipt}
      />

      <Modal open={!!savedSale} onClose={() => setSavedSale(null)} title={t("الفاتورة اتحفظت على الجهاز ده")}>
        <div className="space-y-4 py-2 text-center">
          <div className="mx-auto grid size-12 place-items-center rounded-full bg-primary/10 text-primary"><Check size={24} aria-hidden /></div>
          <p className="text-sm leading-6">{t("هتتبعت لوحدها لما النت يرجع، وتاخد رقمها ساعتها. ما تسجّلهاش تاني.")}</p>
          <dl className="mx-auto grid max-w-xs grid-cols-2 gap-2 text-sm">
            <dt className="text-muted-foreground">{t("الإجمالي")}</dt><dd><Money value={Number(savedSale?.receipt.total ?? 0)} className="font-bold" /></dd>
            <dt className="text-muted-foreground">{t("الرقم المؤقت")}</dt><dd className="num font-bold" dir="ltr">{savedSale && temporaryNumber(savedSale.id)}</dd>
            {D(savedSale?.change).gt(0) && <><dt className="text-muted-foreground">{t("الباقي للعميل")}</dt><dd><Money value={Number(savedSale?.change ?? 0)} className="font-bold" /></dd></>}
          </dl>
          <div className="flex flex-col gap-2 sm:flex-row sm:justify-center">
            <Button autoFocus className="tactile-btn h-11 px-8 font-bold" onClick={() => { setSavedSale(null); barcodeRef.current?.focus(); }}>{t("فاتورة جديدة")}</Button>
            {savedSale && printTemporary && (
              <Button variant="outline" className="tactile-btn h-11 font-bold" onClick={() => { sound.click(); printTemporary(savedSale.id, savedSale.receipt); }}>
                <Printer size={16} aria-hidden /> {t("طباعة إيصال مؤقت")}
              </Button>
            )}
          </div>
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
      <Modal open={!!saleDone} onClose={() => setSaleDone(null)} title={t(saleDone?.before ? "البيعة دي اتسجّلت قبل كده" : saleDone?.status === "quotation" ? "تم حفظ عرض السعر ✓" : "تم تسجيل البيع بنجاح ✓")}>
        <div className="space-y-4 text-center py-2">
          {saleDone?.before ? (
            <AlreadyRecorded number={saleDone.invoice_number} {...saleDone.before} wallet={accountName} />
          ) : (<>
          <div className="size-12 rounded-full bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 grid place-items-center mx-auto">
            <Check size={24} />
          </div>
          <div>
            <p className="text-xs text-muted-foreground">{t(saleDone?.status === "quotation" ? "رقم عرض السعر" : "رقم الفاتورة المسجلة")}</p>
            <p className="num font-mono text-2xl font-black text-foreground mt-0.5 tracking-tight">
              {saleDone?.invoice_number}
            </p>
            {typeof saleDone?.extra?.rx_number === "string" && (
              <p className="mt-1 text-xs text-muted-foreground">
                روشتة <span className="num font-mono font-bold text-foreground">{saleDone.extra.rx_number}</span>
              </p>
            )}
          </div>
          </>)}
          <div className="flex gap-2 justify-center pt-2">
            <Button
              className="tactile-btn font-bold px-6 shadow"
              onClick={() => saleDone && (saleDone.status === "quotation" ? printSale(saleDone.id) : printReceipt(saleDone.id))}
            >
              <Printer size={16} /> {t(saleDone?.status === "quotation" ? "طباعة عرض السعر" : "طباعة الإيصال")}
            </Button>
            <Button variant="outline" className="tactile-btn" onClick={() => setSaleDone(null)}>
              {t("فاتورة جديدة")}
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
