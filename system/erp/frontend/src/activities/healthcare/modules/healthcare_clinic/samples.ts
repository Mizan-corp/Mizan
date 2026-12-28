import type { ModuleSamples } from "@app/framework/types";

export const samples: ModuleSamples = {
  counts: {
    clinic_patients: { rank: 50, ar: ["مريض واحد", "مريضين", "{n} مرضى", "{n} مريض"], en: ["1 patient", "{n} patients"] },
    clinic_appointments: { rank: 51, ar: ["موعد واحد", "موعدين", "{n} مواعيد", "{n} موعد"], en: ["1 appointment", "{n} appointments"] },
    clinic_invoices: { rank: 52, ar: ["فاتورة كشف واحدة", "فاتورتين كشف", "{n} فواتير كشف", "{n} فاتورة كشف"], en: ["1 clinic invoice", "{n} clinic invoices"] },
    clinic_insurance_claims: { rank: 53, ar: ["مطالبة تأمين واحدة", "مطالبتين تأمين", "{n} مطالبات تأمين", "{n} مطالبة تأمين"], en: ["1 insurance claim", "{n} insurance claims"] },
    clinic_departments: { rank: 54, ar: ["قسم واحد", "قسمين", "{n} أقسام", "{n} قسم"], en: ["1 department", "{n} departments"] },
    clinic_inpatient_beds: { rank: 55, ar: ["سرير واحد", "سريرين", "{n} سراير", "{n} سرير"], en: ["1 bed", "{n} beds"] },
  },
};
