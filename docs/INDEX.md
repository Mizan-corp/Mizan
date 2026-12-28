# Documentation index

Every document in this directory, grouped by topic. Standards define how Mizan is built;
topic folders hold the working notes for each area; `decisions/` holds the ADRs that settled
the big questions. When you add a document, add a line here.

Files stay where they are for now: `MODULE_STANDARD.md` alone has ~280 inbound references
(many relative), so a physical regrouping is a separate, link-checked change.

## Start here

- [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) — what Mizan is and how the apps fit together
- [PRODUCT_REQUIREMENTS.md](PRODUCT_REQUIREMENTS.md) — the product requirements document
- [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) — where the product is going
- [srs/00_MASTER_INDEX.md](srs/00_MASTER_INDEX.md) — requirements, one SRS per industry phase
- [decisions/](decisions/) — architecture decision records (ADR-001 through ADR-022; 013 was never used)
- [deploy-homie.md](deploy-homie.md) — deploying to the production server
- [homie-maintenance.md](homie-maintenance.md) — the production server: backups, health checks, housekeeping
- [uploads-offsite-restore-drill.md](uploads-offsite-restore-drill.md) — the off-site copy of uploads: setup, restore, the drill, cost

## Standards

The canon. Code, reviews and designs are measured against these.

- [ENGINEERING_STANDARDS.md](ENGINEERING_STANDARDS.md) — engineering standards and practices
- [API_STANDARDS.md](API_STANDARDS.md) — API standards
- [SECURITY_STANDARDS.md](SECURITY_STANDARDS.md) — security and access standards
- [DATABASE_DESIGN.md](DATABASE_DESIGN.md) — database design and multi-tenancy
- [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) — system architecture
- [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) — design system and visual canon
- [UI_UX_GUIDELINES.md](UI_UX_GUIDELINES.md) — UI/UX guidelines
- [USER_ROLES_AND_PERMISSIONS.md](USER_ROLES_AND_PERMISSIONS.md) — roles, positions, permissions
- [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md) — readiness of the general modules
- [ENGINEERING_REFERENCES.md](ENGINEERING_REFERENCES.md) — the external sources our practices cite

## Module platform

- [MODULE_STANDARD.md](MODULE_STANDARD.md) — the module standard (the contract every module follows)
- [decisions/ADR-022-system-structure.md](decisions/ADR-022-system-structure.md) — endpoint paths, module boundaries, dependencies, response models, how old paths are kept, and how a module carries everything of its own (contribution points, its own migrations)
- [MODULE_CATALOG.md](MODULE_CATALOG.md) — the module catalog
- [modular-core-exploration.md](modular-core-exploration.md) — modular core: map and proposal
- [module-settings-refactor.md](module-settings-refactor.md) — module-based ERP settings
- [wasm-sandbox-design.md](wasm-sandbox-design.md) — WASM sandbox for community modules
- [technical-business-composition.md](technical-business-composition.md) — technical business composition

## Studio and websites

- [decisions/ADR-021-section-types-themes-and-one-editor.md](decisions/ADR-021-section-types-themes-and-one-editor.md) — the contract for public sites: section types with variants, themes, motion, the public runtime, one editor (supersedes parts of ADR-015, ADR-017 and ADR-020)
- [blocks/PLAN.md](blocks/PLAN.md) — milestones and PR-sized slices for ADR-021
- [blocks/CATALOGUE.md](blocks/CATALOGUE.md) — every section type and variant from the four reference sites
- [blocks/ERP-GAPS.md](blocks/ERP-GAPS.md) — what the ERP must add for those sites, with the three activity packages
- [blocks/SYSTEM-REVIEW.md](blocks/SYSTEM-REVIEW.md) — ranked review of the current system: mistakes, risks, fixes
- [studio-gap-register.md](studio-gap-register.md) — Studio gap register
- [studio-allwirya-recreation-gaps.md](studio-allwirya-recreation-gaps.md) — allwirya.live recreation: capability map and gaps
- [studio-render-parity-checkpoint.md](studio-render-parity-checkpoint.md) — render parity checkpoint
- [studio-website-acceptance.md](studio-website-acceptance.md) — website binding acceptance playbook
- [studio-media-compatibility.md](studio-media-compatibility.md) — media compatibility proposal
- [studio-search-form-design.md](studio-search-form-design.md) — search and form blocks design research
- Consent scopes: [v1](studio-consent-scope-v1.md), [v2](studio-consent-scope-v2.md), [v4](studio-consent-scope-v4.md)
- Native pages: [draft page set](native-draft-page-set.md), [page creation](native-page-creation.md), [page titles](native-page-titles.md), [product card acceptance](native-product-card-local-acceptance.md)
- Visitor runtime: [boundary proposal](visitor-runtime-boundary-proposal.md), [V1](visitor-runtime-v1-milestone.md), [V2](visitor-runtime-v2-milestone.md), [V3](visitor-runtime-v3-multipage-milestone.md), [V4](visitor-runtime-v4-gallery-titles-milestone.md)
- [builder/](builder/) — the S2 page engine and page storage
- [builder/card-block.md](builder/card-block.md) — the card block: border tokens, one-link cards, equal height across a row
- [builder/service-request-validate-only.md](builder/service-request-validate-only.md) — validate a services form submit without creating an enquiry (test hook)
- [builder/studio-inspector-labels.md](builder/studio-inspector-labels.md) — the inspector's setting labels and token words, one map with a raw-key fallback
- [branding-onboarding-design.md](branding-onboarding-design.md) — workspace branding and onboarding redesign
- [core-site-reflection-scope.md](core-site-reflection-scope.md) — shared core website reflection scope
- [shop-search-indexing.md](shop-search-indexing.md) — «يظهر في جوجل»: the per-site switch for search engines, off by default

## Help Desk

- [helpdesk-current-status.md](helpdesk-current-status.md) — implementation status, start here
- [helpdesk-navigation.md](helpdesk-navigation.md) — how the Help Desk is reached from the ERP, and where the left navigation still leaves it out
- [helpdesk-srs-gap-assessment.md](helpdesk-srs-gap-assessment.md) — SRS gap assessment
- [helpdesk-unification-impact-map.md](helpdesk-unification-impact-map.md) — unification impact map
- [helpdesk-service-catalog-proposal.md](helpdesk-service-catalog-proposal.md) — service catalog contract proposal
- [helpdesk-property-fsm-handoff-map.md](helpdesk-property-fsm-handoff-map.md) — property-to-field-service handoff map
- [helpdesk-native-write-contract-review.md](helpdesk-native-write-contract-review.md) — native write consolidation review
- [helpdesk-execution-cost-trace.md](helpdesk-execution-cost-trace.md) — execution cost trace
- Acceptance: [history intake](helpdesk-history-intake-acceptance.md), [internal catalog](helpdesk-internal-catalog-acceptance.md), [offering edit](helpdesk-offering-edit-acceptance.md), [read-only work](helpdesk-read-only-work-acceptance.md)
- [helpdesk-consent-scope-v1.md](helpdesk-consent-scope-v1.md) — consent scope v1
- [products-and-helpdesk-domain-boundary.md](products-and-helpdesk-domain-boundary.md) — products and Help Desk are separate domains
- [salon-consulting-absorption-proposal.md](salon-consulting-absorption-proposal.md) — salon and consulting absorption proposal

## Storefront experiments

- [storefront-contract-foundation.md](storefront-contract-foundation.md) — module storefront contract foundation
- [storefront-provider-runtime.md](storefront-provider-runtime.md) — module-provider runtime slice
- [storefront-collection-runtime.md](storefront-collection-runtime.md) — bounded collection mechanics

## Directories

- [decisions/](decisions/) — ADRs
- [srs/](srs/) — software requirements specifications per industry phase
- [developer/](developer/) — developer-facing guides
- [ui-ux-kit/](ui-ux-kit/) — the UI/UX kit: design system, examples, prompts, checks
- [audit/](audit/) — audit reports and remediation
- [builder/](builder/) — page engine documents
- [archive/](archive/) — superseded documents, kept for history
- [deleted-branches-2026-11-26.md](deleted-branches-2026-11-26.md) — branch cleanup record
