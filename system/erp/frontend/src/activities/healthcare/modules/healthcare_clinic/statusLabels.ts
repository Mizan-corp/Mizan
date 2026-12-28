/** What an invoice's and an insurance claim's status say on the clinic's lists (the codes are the server's,
 * healthcare_clinic/models.py). */
export const INVOICE_STATUS: Record<string, string> = { pending: "غير مدفوعة", partial: "مدفوعة جزئياً", paid: "مدفوعة" };
export const CLAIM_STATUS: Record<string, string> = { submitted: "مقدَّمة", approved: "معتمدة", rejected: "مرفوضة", paid: "مدفوعة" };
