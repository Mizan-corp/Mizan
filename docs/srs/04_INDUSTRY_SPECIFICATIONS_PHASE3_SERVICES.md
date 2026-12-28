# Mizan Modular ERP — Software Requirements Specification (SRS)
## Section 04: Phase 3 — Service-Based Systems

---

### Phase Scope
Phase 3 covers Healthcare Clinics/Hospitals. The other service activities left with ADR-023.

---

## 10. Clinic / Hospital ERP (System ID: `HLT`)
*Target Businesses*: Medical Clinics, Polyclinics, Day-Surgery Centers, Community Hospitals.
*Shared Base*: Inherits `CORE-01..15`, `FIN-01..15`, `HR-01..10`, `INV-01..10`, `PHA-01..12` (Pharmacy/Dispensing).

| ID | Requirement | User Roles | Workflows & Acceptance Criteria |
|---|---|---|---|
| **HLT-01** | Electronic Medical Record (EMR) | Physician, Nurse | Longitudinal patient chart: Vitals, Medical History, Allergies, Chronic Conditions, Clinical Progress Notes. HIPAA/GDPR compliant access control. |
| **HLT-02** | Physician Appointment Scheduling | Receptionist, Doctor | Multi-doctor calendar with consultation duration slots, walk-in queuing, cancellation reasons, and automated SMS reminders. |
| **HLT-03** | Encounters & Clinical Diagnoses | Physician | Structured encounter documentation capturing chief complaint, ICD-10 diagnostic coding, and physical exam findings. |
| **HLT-04** | Electronic Prescriptions (e-Rx) | Physician, Pharmacist | Digital prescription generation linked directly to in-clinic pharmacy (`PHA-04`) with dosage instructions and allergy warnings. |
| **HLT-05** | Lab & Radiology Orders | Physician, Lab Tech | Order entry for diagnostic tests; barcode specimen tracking; result entry with normal reference ranges; physician sign-off. |
| **HLT-06** | Patient Billing & Insurance | Billing Clerk, Insurer | Co-pay settlement, deductibles, universal health insurance claims submission, and pre-authorization approvals. |
| **HLT-07** | Inpatient Admission & Discharge | Admissions Clerk | Bed reservation, admission assessment, daily inpatient care charting, discharge summary, and unified discharge billing. |
| **HLT-08** | Ward & Bed Management | Head Nurse | Graphical ward floor plan displaying real-time occupancy (Occupied, Cleaning, Reserved, Maintenance). |
| **HLT-09** | Medical Equipment Calibration | Bio-Med Engineer | Registry of clinical devices (Ultrasound, ECG, Autoclaves) with preventive maintenance schedules and calibration certificates. |
| **HLT-10** | Medical Coding (ICD-10, CPT) | Medical Coder | Translates clinical notes into standard billing codes (ICD-10, CPT) required for private and public insurance reimbursement. |
| **HLT-11** | Patient Consent & Data Privacy | Compliance Officer | Digital patient consent capture, medical record access audit logs, and restricted VIP patient chart protections. |
| **HLT-12** | Clinical Quality & Mortality Reporting | Medical Director | Statistical reporting on hospital-acquired infections, readmission rates within 30 days, patient wait times, and mortality. |

---

