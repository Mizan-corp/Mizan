import { Printer, Pill } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Modal } from "@/components/ui";
import { D, moneyEGP, dateTime } from "@/lib/format";
import { sound } from "@/lib/sound";

export interface PharmacyReceiptData {
  rx_number: string;
  patient_name: string;
  patient_phone?: string;
  patient_national_id?: string;
  doctor_name: string;
  doctor_license?: string;
  diagnosis?: string;
  insurance_company?: string;
  copay_percentage: number;
  total_amount: number;
  patient_paid: number;
  insurance_covered: number;
  drug_trade_name: string;
  scientific_name?: string;
  batch_number?: string;
  quantity: number;
  unit_price: number;
  is_controlled?: boolean;
  created_at?: string;
}

export function PharmacyPrescriptionReceiptModal({
  open,
  onClose,
  data,
}: {
  open: boolean;
  onClose: () => void;
  data: PharmacyReceiptData | null;
}) {
  if (!data) return null;

  function handlePrint() {
    sound.click();
    window.print();
  }

  const dateStr = data.created_at || dateTime(new Date());

  return (
    <Modal open={open} onClose={onClose} title="إيصال صرف تذكرة دوائية رسمي">
      <div className="flex flex-col gap-5">
        <div
          id="pharmacy-print-receipt"
          className="relative rounded-2xl border border-border bg-card p-6 shadow-sm text-foreground"
        >
          {/* Header */}
          <div className="flex items-start justify-between border-b border-border pb-4">
            <div className="flex items-center gap-3">
              <div className="flex size-12 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-xs">
                <Pill className="size-6" />
              </div>
              <div>
                <h3 className="text-base font-black tracking-tight text-foreground">
                  صيدلية ميزان للرعاية الدوائية
                </h3>
                <p className="text-[11px] text-muted-foreground font-medium">
                  إدارة الصرف السريري والتأمين الطبي · إيصال رسمي
                </p>
              </div>
            </div>
            <div className="text-left font-mono text-xs">
              <span className="rounded bg-primary/10 px-2 py-0.5 font-bold text-primary">
                {data.rx_number}
              </span>
              <p className="mt-1 text-[11px] text-muted-foreground">{dateStr}</p>
            </div>
          </div>

          {/* Details */}
          <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
            <div>
              <span className="text-muted-foreground">اسم المريض:</span>
              <p className="font-bold text-foreground">{data.patient_name}</p>
              {data.patient_phone && (
                <p className="text-[11px] text-muted-foreground font-mono">{data.patient_phone}</p>
              )}
              {data.patient_national_id && (
                <p className="text-[10px] text-rose-600 dark:text-rose-400 font-mono">
                  رقم قومي: {data.patient_national_id}
                </p>
              )}
            </div>
            <div>
              <span className="text-muted-foreground">الطبيب المعالج:</span>
              <p className="font-bold text-foreground">{data.doctor_name}</p>
              {data.doctor_license && (
                <p className="text-[11px] text-muted-foreground font-mono">ترخيص: {data.doctor_license}</p>
              )}
            </div>

            {data.diagnosis && (
              <div className="col-span-2 rounded-lg bg-muted/40 p-2 text-[11px]">
                <span className="font-semibold text-muted-foreground">التشخيص الطبي: </span>
                <span className="text-foreground">{data.diagnosis}</span>
              </div>
            )}

            {data.insurance_company && (
              <div className="col-span-2 flex items-center justify-between rounded-lg border border-primary/20 bg-primary/5 px-2.5 py-1.5 text-[11px]">
                <span className="font-medium text-foreground">
                  جهة التأمين: {data.insurance_company}
                </span>
                <span className="font-bold text-primary">
                  نسبة التحمل: {data.copay_percentage}%
                </span>
              </div>
            )}
          </div>

          {/* Dispensed Drug Item */}
          <div className="mt-4 rounded-xl border border-border/80 bg-muted/20 p-3">
            <div className="flex items-start justify-between text-xs">
              <div>
                <p className="font-bold text-foreground flex items-center gap-1.5">
                  {data.drug_trade_name}
                  {data.is_controlled && (
                    <span className="rounded bg-rose-500/15 px-1.5 py-0.2 text-[10px] font-bold text-rose-600">
                      جدول رقابي
                    </span>
                  )}
                </p>
                {data.scientific_name && (
                  <p className="text-[11px] text-muted-foreground font-medium italic">
                    {data.scientific_name}
                  </p>
                )}
                {data.batch_number && (
                  <p className="text-[10px] text-muted-foreground font-mono mt-0.5">
                    رقم التشغيلة (Batch): {data.batch_number}
                  </p>
                )}
              </div>
              <div className="text-left font-mono">
                <span className="text-xs text-muted-foreground">{data.quantity} × {moneyEGP(data.unit_price)}</span>
                <p className="font-bold text-foreground">{moneyEGP(data.total_amount)}</p>
              </div>
            </div>
          </div>

          {/* Pricing & Co-Pay Breakdown */}
          <div className="mt-4 space-y-1.5 border-t border-border pt-3 text-xs">
            <div className="flex justify-between text-muted-foreground">
              <span>القيمة الإجمالية للدواء:</span>
              <span className="num font-semibold">{moneyEGP(data.total_amount)}</span>
            </div>
            {data.insurance_covered > 0 && (
              <div className="flex justify-between text-muted-foreground font-medium">
                <span>تغطية شركة التأمين ({100 - data.copay_percentage}%):</span>
                <span className="num font-semibold text-emerald-600 dark:text-emerald-400">{moneyEGP(D(data.insurance_covered).neg())}</span>
              </div>
            )}
            <div className="flex justify-between border-t border-border/80 pt-2 text-sm font-black text-foreground">
              <span>المبلغ المسدد نقداً من المريض:</span>
              <span className="num font-black text-primary">{moneyEGP(data.patient_paid)}</span>
            </div>
          </div>

          {/* Verification stamp */}
          <div className="mt-4 flex items-center justify-between border-t border-dashed border-border pt-3 text-[10px] text-muted-foreground">
            <div>
              <p className="font-bold text-foreground">الصيدلي المسؤول: د. صيدلي مناوب</p>
              <p>تم الصرف وفق بروتوكول FEFO والاشتراطات الصحية</p>
            </div>
            <div className="rounded border border-border px-2 py-1 text-center font-mono text-[9px]">
              رقم العملية
              <br />
              <span className="font-bold text-foreground">{data.rx_number}</span>
            </div>
          </div>
        </div>

        {/* Modal Controls */}
        <div className="flex items-center gap-2 pt-2 border-t border-border/60">
          <Button
            type="button"
            variant="outline"
            className="flex-1 h-9 text-xs"
            onClick={onClose}
          >
            إغلاق
          </Button>
          <Button
            type="button"
            onClick={handlePrint}
            className="flex-1 h-9 font-bold text-xs gap-1.5 bg-primary hover:bg-primary-hover text-primary-foreground"
          >
            <Printer className="size-3.5" />
            طباعة إيصال الصرف (A5 / 80mm)
          </Button>
        </div>
      </div>
    </Modal>
  );
}
