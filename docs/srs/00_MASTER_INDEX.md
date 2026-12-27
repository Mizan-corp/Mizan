# Mizan Modular ERP — Software Requirements Specification (SRS)
## Master Index & Architecture Blueprint for 30 Business Types

---

### Document Information
- **System**: Mizan Multi-Tenant SaaS & Offline Modular ERP Platform
- **Scope**: Master Architecture, Shared ERP Core, 15 Cross-Industry Engines, 30 Industry-Specific Business Types
- **Standard**: ISO/IEC/IEEE 29148:2018 (Systems and Software Engineering — Life cycle processes — Requirements engineering)
- **Version**: 3.0.0
- **Status**: Approved Architectural Master Specification

---

> **Scope today (ADR-023, 27 Dec 2026).** This specification was written for 30 business types. The ones
> Mizan doesn't intend to build were removed, with their documents: what is left is Retail, Restaurant /
> Café, Pharmacy and Clinic / Hospital. The rest is in the Git history.

## 1. Executive Summary & Architectural Philosophy

Mizan ERP adopts a **Layered Modular Architecture** designed to support 30 distinct business types without code duplication or vendor lock-in. Rather than developing 30 disconnected silos, the platform establishes:

1. **Shared ERP Core**: A common, robust foundation handling multi-tenancy, authorization (RBAC), chart of accounts, general ledger, sales orders, purchase orders, inventory ledgers, employee records, and audit logging.
2. **15 Reusable Cross-Industry Engines**: Autonomous, decoupled engines (e.g., Workflow, Scheduling, Pricing, Subscription Billing, Quality Management, Document Management, Printing & Hardware).
3. **30 Specialized Industry Packages**: Modular extensions grouped across 6 strategic phases that inject domain-specific data entities, workflows, validation rules, screen manifests, and compliance reports.
4. **Multi-Deployment Substrate**: Seamless operation across Cloud SaaS, Local Offline Desktop (.exe with SQLite and HMAC licensing), Local Area Network (LAN), and Dedicated VPS.

---

## 2. Master Taxonomy of the 30 Business Types

```mermaid
flowchart TD
    MizanCore["Mizan Shared ERP Core (83 Core Reqs)"]
    
    MizanCore --> Phase1["Phase 1: Core Business Systems"]
    MizanCore --> Phase3["Phase 3: Service-Based Systems"]

    Phase1 --> B01["01. Retail ERP (RET)"]
    Phase1 --> B02["02. Restaurant / Café ERP (RES)"]
    Phase1 --> B03["03. Pharmacy ERP (PHA)"]

    Phase3 --> B10["10. Clinic & Hospital ERP (HLT)"]
```

---

## 3. Specification Structure & Documentation Index

This specification is organized into detailed documents, each referencing shared requirements by ID:

| Document | Path | Scope |
|---|---|---|
| **Shared ERP Core SRS** | [`01_SHARED_ERP_CORE_SRS.md`](file:///home/ammar/projects/Mizan/docs/srs/01_SHARED_ERP_CORE_SRS.md) | CORE (01-15), FIN (01-15), CRM (01-08), PUR (01-08), INV (01-10), HR (01-10), SYS (01-10), NFR (01-15), 15 Engines |
| **Phase 1: Core Business Systems** | [`02_INDUSTRY_SPECIFICATIONS_PHASE1_CORE.md`](file:///home/ammar/projects/Mizan/docs/srs/02_INDUSTRY_SPECIFICATIONS_PHASE1_CORE.md) | Retail (RET), Restaurant (RES), Pharmacy (PHA) (EDU) |
| **Phase 3: Service-Based Systems** | [`04_INDUSTRY_SPECIFICATIONS_PHASE3_SERVICES.md`](file:///home/ammar/projects/Mizan/docs/srs/04_INDUSTRY_SPECIFICATIONS_PHASE3_SERVICES.md) | Clinic/Hospital (HLT), Law (LAW), Travel (TRV), Hotel (HOT), Gym (GYM), Salon (SAL), Agency (AGE), Field Service (FSM) |

---

## 4. Requirement ID Conventions

Every requirement across the platform adheres to a globally unique alphanumeric identifier format:

`[DOMAIN]-[NUMBER]`

- `CORE-xx`: Core multi-tenant and platform management
- `FIN-xx`: General ledger, accounts payable, accounts receivable, and financial statements
- `CRM-xx`: Customer relationships, sales orders, pricing, and promotions
- `PUR-xx`: Supplier lifecycle, purchase orders, goods receipts, and invoices
- `INV-xx`: Product master, stock ledger, valuation, and physical warehousing
- `HR-xx`: Human resources, attendance, shifts, and localized payroll
- `SYS-xx`: Technical platform foundation, APIs, integrity, and backups
- `NFR-xx`: Non-functional engineering criteria (security, latency, scalability)
- `XENG-xx`: Reusable Cross-Industry Engines (15 engines)
- Industry Specific Prefixes: `RET`, `RES`, `PHA`, `HLT`.

---

## 5. Traceability and Dependency Matrix

```
+---------------------------------------------------------------------------------------------------+
| Module Package        | Mandatory Dependencies                                                    |
+---------------------------------------------------------------------------------------------------+
| Point of Sale (POS)   | INV (Product Master), CRM (Pricing), FIN (Cash & Bank, Invoices)          |
| Pharmacy              | INV (Lot/Serial, FEFO, Expiry), PUR (GRN), POS, HLT (Prescription)        |
| Restaurant & Café     | POS, INV (Stock), RES (Recipe/BOM, Station Routing, KDS)                  |
| Healthcare / Clinic   | CRM (Patients), HR (Doctors), FIN (Insurance Billing), PHA (Dispensing)   |
+---------------------------------------------------------------------------------------------------+
```
