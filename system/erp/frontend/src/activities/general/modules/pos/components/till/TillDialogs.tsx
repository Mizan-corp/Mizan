import { CloudUpload, FileText, Pause, Printer, Settings2, Tag, Trash2, X } from "lucide-react";
import type { ReactNode } from "react";

import { Kbd } from "@/components/kit/kbd";
import { ConfirmDialog, ErrorBox, Modal } from "@/components/ui";
import { D, formatTime } from "@/lib/format";
import { sound } from "@/lib/sound";
import { printReceipt } from "@app/lib/documents";
import { countForm } from "@app/lib/countForm";
import { useErpText } from "@app/lib/erpStrings";
import { useSaleQueue } from "@app/lib/saleSync";
import type { Bill, Till } from "../../hooks/useTill";
import { discountOf, lineAmount } from "../../lib";
import { Amount } from "../Amount";
import { Name } from "../Name";
import { PriceNow } from "../PriceNow";
import { SavedSalesDialog } from "../SavedSales";
import { ThermalReceiptSettingsModal } from "../ThermalReceiptSettingsModal";
import { UnfinishedSale } from "../UnfinishedSale";
import { TillSheet } from "./TillSheet";
import { TILL_WORDS } from "../../tillStrings";

const ITEMS = ["صنف واحد", "صنفين", "{n} أصناف", "{n} صنف"];
export function useItems(): (n: number) => string {
  const { tf } = useErpText(TILL_WORDS);
  return (n) => tf(ITEMS[countForm(n)], { n });
}

/** The held sales: one press brings one back; the one that is open takes its place. */
export function Held({ till }: { till: Till }) {
  const { t, tf } = useErpText(TILL_WORDS);
  const items = useItems();
  const { held, persistHeld, resume, override } = till;
  if (!held.length) return <p className="py-6 text-center text-muted-foreground">{t("مفيش فواتير متعلّقة.")}</p>;
  return (
    <ul className="divide-y divide-line border-y border-line">
      {held.map((b) => {
        const goods = b.cart.reduce((s, i) => { const a = lineAmount(i, b.mode, override); return s.plus(a.minus(discountOf(i.discount, a))); }, D(0));
        return (
          <li key={b.id} className="flex items-center">
            <button type="button" onClick={() => resume(b)} className="flex min-h-14 min-w-0 flex-1 items-center gap-3 px-1 py-2 text-start hover:bg-primary/8">
              <span className="min-w-0 flex-1"><b className="font-semibold text-foreground"><Name short>{b.cart.map((i) => i.product.name).join(t("، "))}</Name></b>
                <small className="text-[13px] text-muted-foreground">{items(b.cart.length)} · <span className="num">{formatTime(new Date(b.at))}</span>{b.mode === "wholesale" && ` · ${t("سعر الجملة")}`}</small></span>
              <Amount v={goods.minus(discountOf(b.discount, goods))} className="text-lg text-foreground" />
            </button>
            <button type="button" aria-label={tf("امسح فاتورة الساعة {time}", { time: formatTime(new Date(b.at)) })} onClick={() => { sound.click(); persistHeld(held.filter((x) => x.id !== b.id)); }}
              className="grid size-11 shrink-0 place-items-center text-muted-foreground hover:text-destructive-ink"><X className="size-4.5" aria-hidden /></button>
          </li>
        );
      })}
    </ul>
  );
}

/** What isn't done on every sale. */
function More({ till, close, hold }: { till: Till; close: () => void; hold: boolean }) {
  const { t, tf } = useErpText();
  const { cart, mode, setMode, saveQuotation, lastSale, setConfirmClear, setHardwareModalOpen, setQueueOpen, ended } = till;
  const queue = useSaleQueue(), here = queue.waiting.length + queue.others.length + queue.failed.length + queue.otherwise.length;
  const row = (icon: ReactNode, name: string, press: () => void, key?: string, off = false) => (
    <li key={name}><button type="button" disabled={off} onClick={press} className="flex min-h-13 w-full items-center gap-3.5 rounded-lg px-2 text-start font-semibold hover:bg-primary/8 disabled:opacity-45">
      {icon}<span className="flex-1">{name}</span>{key && <Kbd>{key}</Kbd>}</button></li>
  );
  const then = (press: () => void) => () => { sound.click(); close(); press(); };
  return (<>
    <ul className="text-base">
      {hold && row(<Pause className="size-5.5" aria-hidden />, t("علّق الفاتورة"), then(() => till.start("hold")), "F4", !cart.length)}
      {row(<FileText className="size-5.5" aria-hidden />, t("احفظها عرض سعر"), () => till.start({ go: () => saveQuotation.mutate(undefined, { onSuccess: close }) }), undefined, !cart.length || ended || till.paying || saveQuotation.isPending)}
      {row(<Tag className="size-5.5" aria-hidden />, t(mode === "wholesale" ? "ارجع لسعر التجزئة" : "بيع بسعر الجملة"), then(() => setMode(mode === "wholesale" ? "retail" : "wholesale")), "F8")}
      {row(<Printer className="size-5.5" aria-hidden />, t("اطبع آخر إيصال"), then(() => void printReceipt(lastSale!.id)), "F7", !lastSale)}
      {here > 0 && row(<CloudUpload className="size-5.5" aria-hidden />, tf("فواتير على الجهاز ده: {n}", { n: here }), then(() => setQueueOpen(true)))}
      {row(<Settings2 className="size-5.5" aria-hidden />, t("الطابعة والورق"), then(() => setHardwareModalOpen(true)), "F10")}
      {row(<Trash2 className="size-5.5" aria-hidden />, t("امسح الفاتورة"), then(() => setConfirmClear(true)), "F9", !cart.length)}
    </ul>
    {saveQuotation.isError && <ErrorBox message={(saveQuotation.error as Error).message} />}
  </>);
}

const KEYS: [string, [string, string][]][] = [
  ["البيع", [["F1", "ابحث أو امسح"], ["↑ ↓", "اختار السطر"], ["+ −", "زوّد أو نقّص"], ["* F6", "اكتب الكمية"], ["/", "خصم: مرة للصنف، ومرتين للفاتورة"], ["Delete", "شيل السطر"], ["F8", "تجزئة أو جملة"], ["F9", "امسح الفاتورة"]]],
  ["الدفع", [["Enter", "والخانة فاضية: اكتب اللي استلمته"], ["F2", "ادفع"], ["F3", "آجل على حساب عميل"], ["F4", "علّق الفاتورة أو رجّع المتعلّقة"], ["F7", "اطبع آخر إيصال"], ["F10", "الطابعة والورق"], ["Esc", "ارجع خطوة"], ["?", "المفاتيح دي"]]],
];
function Keys() {
  const { t } = useErpText();
  return (
    <div className="grid gap-6 sm:grid-cols-2">
      {KEYS.map(([title, keys]) => (
        <section key={title}><h3 className="mb-2 font-bold">{t(title)}</h3>
          <dl>{keys.map(([k, what]) => <div key={k} className="flex min-h-10 items-center gap-3 border-b border-line py-1.5"><dt className="flex w-16 shrink-0 gap-1" dir="ltr">{k.split(" ").map((x) => <Kbd key={x}>{x}</Kbd>)}</dt><dd>{t(what)}</dd></div>)}</dl></section>
      ))}
      <p className="text-muted-foreground sm:col-span-2">{t("كمية قبل المسح: اكتب «2.5*» وبعدين امسح الصنف.")}</p>
    </div>
  );
}

/** `phone`: from the bottom of the screen, and with what the counter has beside the sale. */
export function TillDialogs({ till, phone = false }: { till: Till; phone?: boolean }) {
  const { t } = useErpText(TILL_WORDS);
  const Box = phone ? TillSheet : Modal;
  return (<>
    <Box open={till.moreOpen} onClose={() => till.setMoreOpen(false)} title={t("المزيد")}><More till={till} hold={phone} close={() => till.setMoreOpen(false)} /></Box>
    <Box open={till.resumeOpen} onClose={() => till.setResumeOpen(false)} title={t("الفواتير المتعلّقة")}><Held till={till} /></Box>
    <Modal open={till.shortcutsModalOpen} onClose={() => till.setShortcutsModalOpen(false)} title={t("مفاتيح الكيبورد")} wide><Keys /></Modal>
    <ConfirmDialog open={till.confirmClear} onClose={() => till.setConfirmClear(false)} onConfirm={till.clearCart} title={t("تمسح الفاتورة؟")} message={t("كل الأصناف اللي فيها هتتشال. لو العميل راجع، علّقها أحسن.")} confirmLabel={t("امسحها")} />
    {till.priceNow && <PriceNow key={till.priceNow.product.id} name={till.priceNow.product.name} onClose={() => till.setPriceNow(null)}
      onPrice={(price) => { const { product, qty, available } = till.priceNow!; till.addToCart(product, qty, available, price); till.setPriceNow(null); }} />}
    <SavedSalesDialog open={till.queueOpen} onClose={() => till.setQueueOpen(false)} />
    <UnfinishedSale sale={till.unfinished} onPrint={(id) => void printReceipt(id)}
      onBack={(sale) => till.putBack(sale.bill as Bill, t("السلة فيها أصناف، فوُضعت البيعة المرفوضة في الفواتير المعلقة"))} />
    <ThermalReceiptSettingsModal isOpen={till.hardwareModalOpen} onClose={() => till.setHardwareModalOpen(false)} />
  </>);
}

