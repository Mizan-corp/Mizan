# Mizan ERP — Module Catalog

Every module, generated from the manifests by `python manage.py module catalog` (a test fails when
it's out of date); ids are folder names. A business activity is one folder (ADR-010):
`system/core/backend/app/activities/<activity>/modules/<module_id>/`, screens in
`system/erp/frontend/src/activities/<activity>/modules/<module_id>/`, with the activity's variants of
other activities' modules in `activities/<activity>/variants/<module>/`.
Status: **active** (built, offered) or *planned* (laid out from the SRS, not offered yet).

## General (`general`, general)

يرثه كل نشاط: جهات الاتصال، الأصناف، المخزون، المبيعات، المشتريات، المالية، نقاط البيع، الموظفون، التقارير

Turns on: `core`, `contacts`, `inventory`, `operations`, `sales`, `purchases`, `finance`, `pos`, `hr`.

| Module | Name | Status | What it does |
|---|---|---|---|
| `accounting` | Accounting (double-entry ledger) | **active** | القيود بتتسجّل لوحدها من البيع والشراء والخزنة والمصروفات والمرتبات، ومعاها القيود اليدوية وميزان المراجعة وقائمة الدخل والميزانية… |
| `assets` | Asset management | *planned* |  |
| `contacts` | Contacts & Partners | **active** | العملاء والموردين: كشف حساب لكل واحد، اللي ليه واللي عليه، وحد البيع بالآجل. |
| `customer_portal` | Customer portal | *planned* |  |
| `documents` | Document management | *planned* |  |
| `finance` | Finance & Treasury | **active** | الخزن والحسابات البنكية والمحافظ، والمصروفات واعتمادها، وحركة الفلوس كل يوم، وإقفال الشهر. |
| `guides` | Guides | **active** | مقالات قصيرة يكتبها المحل على موقعه، تجاوب على سؤال الزبون وتوصّله لخدمة أو منتج. |
| `helpdesk` | Help Desk | **active** | قايمة الخدمات اللي بتقدّمها، وطلبات الخدمة اللي بتيجي من عملائك. |
| `hr` | Human Resources & Payroll | **active** | بيانات الموظفين والحضور والانصراف، ومرتبات كل شهر، والسلف والخصومات. |
| `inventory` | Inventory & Supply | **active** | منتجاتك وكمياتها في كل فرع ومخزن، والجرد والتسويات. |
| `loyalty` | Loyalty rewards | *planned* |  |
| `operations` | Stock Operations | **active** | التحويل بين الفروع والمخازن، وطلبات النواقص واعتمادها وصرفها. |
| `pos` | Point of Sale (POS) | **active** | البيع السريع بالباركود أو باللمس، وفتح الوردية وتسليم الدرج. |
| `pricing` | Pricing engine | *planned* |  |
| `projects` | Project management | *planned* |  |
| `purchases` | Purchases & Procurement | **active** | طلبات الشراء واستلام البضاعة وفواتير الموردين، وأسعار كل مورد قبل كده. |
| `quality` | Quality management | *planned* |  |
| `repairs` | Repairs | **active** | استلام أجهزة العملاء للصيانة ومتابعتها بمراحل نشاطك لحد التسليم، بكود لكل تذكرة. يشتغل لوحده من غير موقع، ولو عندك موقع العميل يتابع… |
| `reporting` | Reports | **active** | المبيعات والأرباح والمخزون وحركة الفلوس والديون، وكل واحد بيشوف فروعه بس. |
| `sales` | Sales & Invoicing | **active** | الفواتير وعروض الأسعار والمرتجعات، ومين دفع ومين لسه عليه. |
| `scheduling` | Scheduling engine | *planned* |  |
| `storefront` | Tenant Storefront & Omnichannel Ordering | *planned* | موقع إلكتروني ومتجر لكل منشأة مع مصمم صفحات وقوالب (ADR-015). النسخة السابقة متوقفة حتى إعادة البناء. |
| `subscription_billing` | Subscription billing | *planned* |  |
| `supplier_portal` | Supplier portal | *planned* |  |
| `website` | Website | **active** | موقع محلك: الطلبات والرسايل اللي جاية منه، والمنتجات اللي بتظهر فيه، وتصميمه. |
| `workflow` | Workflow engine | *planned* |  |

## Dental clinic (`dental`, health)

ملفات المرضى ومواعيد الكشف، والعلاجات وأسعارها، وموقع للعيادة

Turns on: `clinic`, `helpdesk`, `finance`, `hr`, `website`, `site`. Adapts: `clinic`, `helpdesk`.

## Repair & electronics shop (`electronics`, commerce)

بيع لابتوبات وموبايلات وإكسسوارات، وصيانة أجهزة بكود متابعة للعميل

Turns on: `pos`, `inventory`, `sales`, `purchases`, `finance`, `hr`, `repairs`, `helpdesk`, `website`, `site`. Adapts: `helpdesk`, `inventory`, `repairs`.

## Fashion retail (`fashion`, commerce)

ملابس رجالي وحريمي وأطفال: كاشير ومخزون القطع، وموقع بيستقبل الطلبات بمراحلها

Turns on: `pos`, `inventory`, `sales`, `purchases`, `finance`, `hr`, `website`, `site`. Adapts: `inventory`, `site`.

## Healthcare (`healthcare`, health)

ملفات مرضى، حجز مواعيد، روشتات، وفواتير تأمين طبي

Turns on: `clinic`, `pharmacy`, `finance`, `inventory`, `hr`.

| Module | Name | Status | What it does |
|---|---|---|---|
| `admissions` | Inpatient Admission & Discharge Management | *planned* | أوامر التنويم، تسكين الأسرة، تحويلات الأجنحة، ملخصات الخروج، ومتابعة الإقامة السريرية. |
| `appointments` | Appointment & Scheduling Management | *planned* | حجز المواعيد، جداول الأطباء، منع التعارض، قوائم الانتظار، وإدارة دور الانتظار اللحظي. |
| `beds` | Bed, Ward & Room Management | *planned* | مخطط الأجنحة، حالة الأسرة اللحظية (شاغر، مشغول، تعقيم، صيانة)، وتسعيرة الإقامة اليومية. |
| `clinic` | Healthcare & Clinic/Hospital ERP | **active** | ملفات المرضى، والمواعيد والكشف، والروشتات، والتحاليل، والتأمين. |
| `consultation` | Consultation & Clinical Workflow | *planned* | توثيق الكشف السريري (SOAP)، الشكوى الحالية، التشخيص (ICD-10)، الوصفات والطلبات الطبية. |
| `electronic_prescriptions` | Electronic prescriptions | *planned* |  |
| `emergency` | Emergency Department & Triage Management | *planned* | استقبال الطوارئ، تصنيف خطورة الحالات (ESI 1-5)، مسارات الإنعاش السريع، وتسكين أسرة الطوارئ. |
| `emr` | Longitudinal Electronic Medical Records (EMR) | *planned* | العلامات الحيوية، التاريخ المرضي والجراحي، الحساسيات الدوائية، الأمراض المزمنة، والمرفقات. |
| `equipment_maintenance` | Medical Equipment & Maintenance Management | *planned* | سجل الأجهزة الطبية، الصيانة الوقائية، شهادات المعايرة الدورية، وتذاكر الأعطال والإصلاح. |
| `facility_management` | Healthcare Facility & Organization Management | *planned* | إدارة المنشآت الطبية، المستشفيات، الفروع، الأقسام، العيادات، وساعات العمل والاعتمادات. |
| `health_insurance` | Insurance & Claims Management | *planned* | شركات التأمين، بوالص المرضى، الموافقات المسبقة، تقديم المطالبات الإلكترونية، والتسوية والرفض. |
| `hospital_analytics` | Clinical Analytics & Business Intelligence | *planned* | نسبة إشغال الأسرة (BOR)، متوسط مدة الإقامة (ALOS)، إنتاجية الأطباء، ومؤشرات الجودة ومكافحة العدوى. |
| `hospital_pharmacy` | Hospital Pharmacy & Medication Management | *planned* | دليل الأدوية والبدائل، صرف الروشتات الرقمية، تتبع الصلاحيات (FEFO)، وسجل الأدوية المراقبة. |
| `laboratory` | Laboratory Information Management (LIS) | *planned* | دليل الفحوصات، باركود العينات، النتائج المخبرية، المعدلات الطبيعية، والتنبيه بالقيم الحرجة. |
| `medical_accounting` | Accounting & Healthcare Financial Management | *planned* | مراكز تكلفة الأقسام، عمولات وأتعاب الأطباء، إيرادات العيادات والأجنحة، وقيود اليومية التلقائية. |
| `medical_billing` | Billing, Invoicing & Patient Accounts | *planned* | تسعيرة الخدمات، فواتير الكشوفات والإجراءات، حساب نسبة التحمل، سندات القبض، ودفعات المرضى. |
| `medical_staff` | Doctor & Medical Staff Management | *planned* | ملفات الأطباء، التخصصات، التراخيص المهنية، بدلات الكشفية، وجداول المناوبات والورديات. |
| `medical_supplies` | Medical Inventory & Procurement | *planned* | المستلزمات الطبية، أدوات الجراحة، تتبع التشغيلات والصلاحيات، طلبات الشراء، وأرصدة الأقسام. |
| `medical_workforce` | HR & Clinical Workforce Management | *planned* | تراخيص المزاولة الطبية، الامتيازات السريرية، ساعات التعليم الطبي المستمر (CME)، وتبادل الورديات. |
| `nursing` | Nursing Care & Medication Administration | *planned* | خطة الرعاية التمريضية، سجل إعطاء الدواء (MAR)، توازن السوائل، وتقارير تسليم الورديات. |
| `patient_identity` | Patient Registration & Master Patient Index | *planned* | ملفات المرضى، الرقم الطبي الموحد (MRN)، الهوية الوطنية، فحص الازدواجية، ودمج السجلات. |
| `patient_notifications` | Healthcare Notifications & Alerts | *planned* | تذكير المواعيد عبر SMS/واتساب، تنبيهات النتائج المخبرية الحرجة، استدعاء الأطباء، وإشعارات الفواتير. |
| `patient_portal` | Patient Portal & Digital Services | *planned* | حسابات المرضى، حجز المواعيد الذاتي، استعراض نتائج التحاليل والأشعة، وسجل الوصفات والتقارير. |
| `radiology` | Radiology & Imaging Management (RIS/PACS) | *planned* | طلبات الأشعة (X-Ray, CT, MRI, US)، أجهزة التصوير، تقارير أطباء الأشعة، وحالة الفحوصات. |
| `surgery` | Operating Room & Surgery Management | *planned* | جدولة غرف العمليات، الفريق الجراحي والتخدير، قائمة التحقق الجراحية (WHO)، وغرفة الإفاقة. |
| `telemedicine` | Telemedicine & Virtual Consultations | *planned* | جلسات الفيديو المشفرة، غرف الانتظار الافتراضية، التوثيق السريري عن بعد، والروشتات الرقمية. |

## Pharmacy (`pharmacy`, health)

دواء، تشغيلات، تواريخ صلاحية، ورقابة صرف

Turns on: `pharmacy`, `batches`, `inventory`, `pos`, `finance`. Adapts: `inventory`, `pos`.

| Module | Name | Status | What it does |
|---|---|---|---|
| `batches` | Batches and expiry (FEFO) | **active** | رقم التشغيلة وتاريخ الصلاحية لكل صنف في كل فرع: البيع من الأقرب انتهاءً، والمنتهي والمحجوز مبيتباعش، وتعرف كل تشغيلة راحت فين. |
| `drug_interactions` | Drug interaction checking | *planned* |  |
| `drug_master` | Drug master | *planned* |  |
| `insurance_claims` | Insurance claims | *planned* |  |
| `pharmacy` | Pharmacy & Medication Dispensing | **active** | أدويتك بالاسم التجاري والعلمي وبدايل كل دواء، وكل روشتة متسجّلة مع بيعتها، وسجل الأدوية المراقبة باسم المريض والدكتور. |
| `prescriptions` | Prescriptions | *planned* |  |
| `recalls` | Recalled and quarantined medication | *planned* |  |

## Restaurant (`restaurant`, food_hospitality)

إدارة صالة، طاولات، وشاشات مطبخ KDS تفاعلية وRestaurant-POS

Turns on: `restaurant`, `pos`, `inventory`, `finance`. Adapts: `pos`.

| Module | Name | Status | What it does |
|---|---|---|---|
| `delivery` | Delivery platforms | *planned* |  |
| `kitchen_display` | Kitchen Display System | **active** | الطلبات على شاشة المطبخ والبار أول ما تتسجّل، بالترتيب ووقت التحضير. |
| `menu` | Menu and modifiers | *planned* |  |
| `recipes` | Recipes and ingredient BOM | *planned* |  |
| `restaurant` | Restaurant & Dining Hall | **active** | خريطة الصالة والطاولات والحجز، وحساب كل طاولة وهي شغّالة. |
| `tables` | Table management and floor plan | *planned* |  |
| `waste` | Food waste and spoilage | *planned* |  |

## Retail (`retail`, commerce)

سوبرماركت ومحلات ومعارض: بيع بالباركود والميزان، ومخزون وحسابات

Turns on: `pos`, `inventory`, `sales`, `finance`, `hr`. Adapts: `pos`.

## Platform modules (`app/platform/`)

| Module | Name | What it does |
|---|---|---|
| `automation_worker` | Background Automation & Cron Worker | جدولة وأتمتة العمليات اليومية: إغلاق الورديات التلقائي منتصف الليل، متابعة اشتراكات المستأجرين، وإنشاء التقارير والتنبيهات الدورية. |
| `community` | Community modules | وحدات مجتمع المطورين المثبتة من ملف (.mzm): سجلاتها وشاشاتها وصلاحياتها (ADR-007). |
| `core` | Base & Core System | المحرك الأساسي للنظام، إدارة المستأجرين، المستخدمين، الصلاحيات، الإعدادات، وسجل التدقيق الرقابي. |
| `customization` | Tenant customization |  |
| `i18n` | Internationalization & Multi-language | التبديل بين العربية والإنجليزية مع التكييف الديناميكي لاتجاه الواجهة (RTL / LTR) والخطوط. |
| `layout_studio` | Layout Studio | Admin layout studio: edits activity layouts (menu, home, dashboard per role) with drafts and publish. The admin API's (/admoon/layouts);… |
| `marketplace` | Module marketplace and self-configuration |  |
| `site` | Site | باني المواقع: صفحات الموقع ومسوداتها ونشرها ومراجعاتها (ADR-015، الخطوة S2). |
| `themes` | Themes | مظهر المنشأة: ألوان وخطوط وحركة، من ميزان ومن نشاطها ومن حزم المطورين الموقّعة (ADR-010). |

## Connectors (`app/integrations/`)

| Module | Name | What it does |
|---|---|---|
| `eta_einvoice` | Tax authority e-receipts |  |
| `fawry` | Fawry payments |  |
| `instapay` | InstaPay payments |  |
| `pos_hardware` | Receipt printer | طابعة إيصالات المحل: ورق 80 مم أو 58 مم من الإعدادات أو من الكاشير (F10)، والكلام اللي على الإيصال من الإعدادات. |
| `webhooks` | Integration engine and webhooks |  |
| `whatsapp_gateway` | WhatsApp Business | ربط رقم المحل على واتساب للأعمال عشان الإيصالات والرسايل تتبعت منه. |

## From outside developers

Community modules, theme packs and whole activities from developers are installed per workspace
from signed packages (ADR-007, ADR-010); they aren't in this catalogue. See `dev.allmizan.live/docs`.
