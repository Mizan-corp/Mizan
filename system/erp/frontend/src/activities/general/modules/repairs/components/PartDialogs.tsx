import { useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { readAmount } from "@/lib/format";
import { ProductPicker } from "@activities/general/modules/inventory/components/ProductPicker";
import { AmountInput } from "@app/components/AmountInput";
import { useBranch } from "@app/components/AppShell";
import { newLocalId } from "@app/lib/offline";
import { moneyText } from "@app/platform/site/money";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { useUILang } from "@app/platform/site/studio/uiStrings";
import type { FoundPart, RepairsClient, Ticket, TicketBill, TicketPart } from "../api";
import { said, TOUCH } from "../ticketView";

type Common = { ticket: Ticket; api: RepairsClient; onSaved: (bill: TicketBill) => void; onClose: () => void };

/** Put a part on the ticket: it leaves the branch's stock now. */
export function AddPartDialog({ open, bill, ...rest }: Common & { open: boolean; bill: TicketBill }) {
  const lang = useUILang();
  return (
    <Dialog open={open} onOpenChange={(next) => !next && rest.onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {open && <AddPartForm bill={bill} {...rest} />}
      </DialogContent>
    </Dialog>
  );
}

function AddPartForm({ ticket, bill, api, onSaved, onClose }: Common & { bill: TicketBill }) {
  const lang = useUILang();
  const { warehouses, branchId } = useBranch();
  // The parts of a ticket all leave one branch, the one it is billed in. The first leaves where the device is, for who works there.
  const branch = bill.branch_id ?? warehouses.find((w) => w.id === ticket.branch?.id)?.id ?? branchId;
  // The part's own id: pressed twice, or sent again after the network dropped, it is still one part.
  const [picked, setPicked] = useState<{ id: string; product: FoundPart } | null>(null);
  const [typed, setTyped] = useState("1");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const qty = readAmount(typed, 3);
  const product = picked?.product;
  const unpriced = !!product && !(Number(product.price) > 0);
  const valid = !!product && !unpriced && !!branch && !!qty?.gt(0);
  const money = (amount: string) => moneyText(amount, lang, ticket.price?.currency);
  const priced = (p: FoundPart) => (Number(p.price) > 0 ? money(p.price) : t("من غير سعر"));
  const left = (p: FoundPart) => <span className={Number(p.left) > 0 ? "" : "text-warning-ink"}>{Number(p.left) > 0 ? tf("باقي {n}", { n: p.left! }) : t("خلص من الفرع")}</span>;

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!picked || !valid || busy) return;
    setBusy(true);
    setError("");
    try {
      onSaved(await api.addPart(ticket.id, { id: picked.id, product_id: picked.product.id, warehouse_id: branch!, qty: qty!.toFixed() }));
      onClose();
    } catch (err) {
      setError(said(err, "مقدرناش نضيف القطعة. جرّب تاني."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{t("ضيف قطعة")}</DialogTitle>
        <DialogDescription className="text-start">
          {branch ? tf("القطعة بتخرج من مخزون {branch} أول ما تضيفها.", { branch: warehouses.find((w) => w.id === branch)?.name ?? t("الفرع ده") }) : t("اختار الفرع من فوق الأول.")}
        </DialogDescription>
      </DialogHeader>
      {product ? (
        <>
          <div className="flex items-center justify-between gap-3 text-sm">
            <span className="flex min-w-0 flex-col">
              <bdi className="font-medium">{(lang === "en" && product.name_en) || product.name}</bdi>
              <span className="text-muted-foreground"><bdi>{priced(product)}</bdi>{product.left !== null && <> · {left(product)}</>}</span>
            </span>
            <Button type="button" className={TOUCH} variant="outline" onClick={() => { setPicked(null); setError(""); }}>{t("غيّرها")}</Button>
          </div>
          {unpriced ? <p role="alert" className="m-0 text-sm text-destructive-ink">{t("القطعة دي لسه من غير سعر. حط لها سعر من المنتجات الأول.")}</p> : (
            <div className="flex flex-col gap-1.5 text-sm">
              <label htmlFor="repair-part-qty">{t("الكمية")}</label>
              <AmountInput id="repair-part-qty" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" places={3} positive value={typed} onChange={setTyped}
                note={!typed.trim() ? t("اكتب الكمية عشان تقدر تضيفها.") : qty && !qty.eq(1) && tf("الإجمالي {amount}", { amount: money(qty.times(product.price).toFixed(2)) })} />
            </div>
          )}
        </>
      ) : branch && (
        <ProductPicker<FoundPart> onPick={(p) => setPicked({ id: newLocalId(), product: p })} placeholder={t("ابحث بالاسم أو الكود أو الباركود")}
          find={{ key: `${ticket.id}:${branch}`, run: (q) => api.findParts(ticket.id, branch, q) }}
          aside={(p) => <span className="shrink-0 text-xs text-muted-foreground"><bdi>{priced(p)}</bdi>{p.left !== null && <> · {left(p)}</>}</span>} />
      )}
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={!valid || busy}>{t("ضيفها")}</Button>
      </DialogFooter>
    </form>
  );
}

/** What the customer pays for one part, up to its own price. Open while `part` is set. */
export function LowerPriceDialog({ part, ...rest }: Common & { part: TicketPart | null }) {
  const lang = useUILang();
  return (
    <Dialog open={!!part} onOpenChange={(next) => !next && rest.onClose()}>
      <DialogContent dir={lang === "en" ? "ltr" : "rtl"} className="text-start sm:max-w-md">
        {part && <LowerPriceForm part={part} {...rest} />}
      </DialogContent>
    </Dialog>
  );
}

function LowerPriceForm({ part, ticket, api, onSaved, onClose }: Common & { part: TicketPart }) {
  const lang = useUILang();
  const [typed, setTyped] = useState(Number(part.price).toString());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const price = readAmount(typed, 2);
  const list = moneyText(part.list_price, lang, ticket.price?.currency);
  const above = !!price?.gt(part.list_price);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!price || above || busy) return;
    setBusy(true);
    setError("");
    try {
      onSaved(await api.lowerPart(ticket.id, part.id, price.toFixed(2)));
      onClose();
    } catch (err) {
      setError(said(err, "مقدرناش نحفظ السعر."));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={save} className="flex flex-col gap-4">
      <DialogHeader>
        <DialogTitle>{tf("سعر {name}", { name: (lang === "en" && part.name_en) || part.name })}</DialogTitle>
        <DialogDescription className="text-start">{t("سعر الإصلاح مش بيتغيّر: اللي ينقص من القطعة بيزيد في المصنعية.")}</DialogDescription>
      </DialogHeader>
      <div className="flex flex-col gap-1.5 text-sm">
        <label htmlFor="repair-part-price">{t("سعر الواحدة")}</label>
        <AmountInput id="repair-part-price" className="pointer-coarse:h-11" autoComplete="off" dir="ltr" value={typed} onChange={setTyped} aria-invalid={above}
          note={!above && tf("سعرها في المنتجات {amount}", { amount: list })} />
        {above && <p role="alert" className="m-0 text-xs text-destructive-ink">{tf("السعر ينفع يقل عن {amount}، ما يزيدش.", { amount: list })}</p>}
      </div>
      {error && <p role="alert" className="m-0 text-sm text-destructive-ink">{error}</p>}
      <DialogFooter>
        <Button type="button" className={TOUCH} variant="outline" onClick={onClose}>{t("إلغاء")}</Button>
        <Button type="submit" className={TOUCH} disabled={!price || above || busy}>{t("احفظ السعر")}</Button>
      </DialogFooter>
    </form>
  );
}
