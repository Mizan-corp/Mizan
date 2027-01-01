# Healthcare & Clinic/Hospital ERP

السجلات الطبية الإلكترونية (EMR)، حجز المواعيد والكشوفات، الروشتات الرقمية (e-Rx)، الفحوصات والتحاليل، وإدارة غرف وأسِرّة التنويم والمطالبات التأمينية.

## Module ID
`clinic`

## Category
healthcare

## Dependencies
core, inventory, finance

## Patient-level clinical access (#113)

Clinical data (encounters, prescriptions, lab orders, allergies, chronic conditions, blood group)
is read and written per patient; the rules are in `service.py`:

- `clinic:doctor` / `clinic:nurse`: patients whose care team they are on (`clinic_care_team`),
  plus break-glass grants (`POST /clinic/patients/{id}/break-glass`, reason ≥ 10 characters,
  60 minutes, audited and notified to `clinic:privacy` holders).
- `clinic:all_patients`, or the setting `patient_access` = `all`: every patient.
- Pharmacy and lab queues: non-clinicians with `clinic:dispense` / `clinic:lab` see every
  prescription / lab order.
- Reception and billing get the patient list with clinical fields set to `null`
  (`clinical_access: false`).
- Booking with `doctor_user_id` (from `GET /clinic/clinicians`) puts the doctor on the care team;
  `clinic:manage` manages the team (`/clinic/patients/{id}/care-team`); nobody adds themselves to
  a patient they don't already reach.
- Every clinical read is logged in `clinic_access_log`. `clinic:privacy`: `GET /clinic/access-log`,
  `GET /clinic/break-glass`, `POST /clinic/break-glass/{id}/review` and `/revoke`.

## Screen (system/erp/frontend/src/activities/healthcare/modules/clinic/)

- `ClinicHealthcarePage.tsx`: routing (`?tab=`), permissions, data and the
  open dialog only; `ClinicContext.tsx` (typed `useClinic()`) hands them to the parts.
- `types.ts`: the API records (Patient, Appointment, Encounter, Prescription, LabOrder, Bed,
  Invoice, Claim, Clinician); `useClinicData.ts`: the queries; `useClinicActions.ts`: row actions
  and the mutation helper (typed toasts with the server's `detail`); `permissions.ts`:
  `useClinicPerms()`.
- `tabs/`: one file per tab. `components/`: the dialogs (`RegisterPatientDialog`,
  `BookAppointmentDialog`, `EncounterDialog`, `PrescriptionDialog`, `LabOrderDialog`,
  `AdmitBedDialog`, `LabResultDialog`, each owning its form and request; `ClinicDialogs` picks the
  open one), the page parts (`ClinicHeader`, `ClinicKpis`, `ClinicTabsBar`), and the #113 dialogs (`BreakGlassDialog`, `CareTeamDialog`).

## Errors and feedback (#48)

Every list on the screen goes through `components/QueryState.tsx`: a loading line while it
loads, and on failure the shared `ErrorBox` with the server's Arabic message and «إعادة المحاولة»
(never a silent empty list); smaller lists (care team, clinicians, patient picker, privacy tables)
use `InlineRetry`. Changes go through `useClinicMutation` / `useDialogMutation`
(`useClinicActions.ts`): `toast("success", …)` or `toast("error", <server detail>)`; a dialog
stays open on an error so the user can correct it, and its submit button waits while sending.

## Search and pagination (#39)

`GET /clinic/patients` (search: name, MRN, national id, phone) and `GET /clinic/appointments`
(search: patient, doctor, reference; filters `doctor_name`, `appointment_date`, `status`) take
`page` (from 1) and `page_size` (default 25, at most 100) and always return
`{items, total, page, pages}`. Patient rows keep the #113 redaction, and a page read clinically is
logged. On the screen the search box is debounced (300 ms) and sent to the server, each list has
a pager, and the dialogs pick patients with `PatientPicker` (the same search, 20 at a time).
Tests: `system/erp/backend/tests/test_clinic_pagination.py`.

## Role separation (#131)

Every route checks the permission its guard names (`require_clinic_manage`, `_booking`, `_queue`,
`_doctor`, `_ward`, `_lab`, `_dispense`, `_billing`); the umbrella `clinic` (admin, manager) passes
them all, and the standard clinical roles don't hold it. The table of who does what is in
`docs/USER_ROLES_AND_PERMISSIONS.md` (§2). The screen mirrors the guards with `useClinicPerms()`
(`permissions.ts`). Dispensing and lab invoices carry neutral line text (no medication or test
name). `GET /clinic/summary` returns the money figures only to `clinic:billing`. Migration
`v84_clinic_role_separation`; tests `system/erp/backend/tests/test_clinic_role_separation.py`.

## Departments, rooms and rosters (#36)

- `GET /clinic/departments` (seeds the usual departments for a clinic with none), `POST`/`PUT
  /clinic/departments/{id}`; `GET/POST/PUT /clinic/rooms`; `GET/POST/PUT/DELETE /clinic/schedules`
  (doctors' weekly rosters: weekday 0 = Monday … 6 = Sunday, `HH:MM` times, slot length). Reading is
  open to the clinic; changes need `clinic:manage`. Roster rows of the same doctor or room don't overlap.
- Booking: `GET /clinic/clinicians?department_id=` lists the department's rostered doctors,
  `GET /clinic/schedule/slots?doctor_user_id=&date=` the doctor's slots that day and whether each is
  free. `POST /clinic/appointments` takes `department_id` (and keeps `department` = its name), puts a
  rostered doctor's appointment inside the roster (its department and room), stores `time_slot` as
  `HH:MM` ("11:30 AM" is still read) and refuses (409) an appointment overlapping another
  non-cancelled one of the same doctor or room; rescheduling follows the same rules. A doctor with
  no roster is booked at any time, as before. Logic in `scheduling.py`, routes in
  `routes/scheduling.py`; screen: the «الأقسام والجداول» tab (`tabs/SchedulingTab.tsx`) and the
  booking dialog. Migration `v85_clinic_departments_rosters`; tests
  `system/erp/backend/tests/test_clinic_scheduling.py`.

## Referrals (#45)

- `POST /clinic/referrals` (clinic:doctor, with access to the patient's record): department, an
  optional doctor on its roster, priority (`routine`/`urgent`/`emergency`), reason, triage notes and
  the encounter it came from. The receiving doctors are notified.
- `GET /clinic/referrals?box=incoming|outgoing|all`: incoming = named to me, or to a department I'm
  rostered in (any doctor for a department with no roster) with no doctor named; `all` is for
  `clinic:manage`, without the reason and triage notes. Rows with clinical text are logged
  (`referrals`).
- `POST /clinic/referrals/{id}/accept`: the receiving doctor joins the care team (`consultant`) and
  so reaches the record; `/decline` (with a reason) and `/complete`. The sender is notified.
- `GET /clinic/referrals/{id}`: the encounter summary (the referral's encounter or the latest) only
  for those who reach the record, logged as `referral`.
- Screen: the «الإحالات» tab (`tabs/ReferralsTab.tsx`), «إحالة» on patient rows and encounter cards
  (`components/ReferralDialog.tsx`). Migration `v86_clinic_referrals`; tests
  `system/erp/backend/tests/test_clinic_referrals.py`.

## Vitals trends (#42)

`GET /clinic/patients/{id}/vitals-history` (access to the record, logged as `vitals`): per
encounter, oldest first, blood pressure, heart rate, SpO2, temperature and blood glucose (null when
not recorded), plus reported numeric blood-glucose lab results (`glucose_labs`). Encounters record
`blood_glucose` (mg/dL, optional; migration `v87_clinic_encounter_glucose`). Screen: the patient
chart dialog (`components/PatientChartDialog.tsx` → `VitalsPanel.tsx`: latest values with
sparklines, Recharts trend lines through the kit's `ChartContainer`), opened from «الملف» on a
patient row and «مؤشرات المريض» on an encounter card. Tests `system/erp/backend/tests/test_clinic_vitals.py`.

A vital nobody measured is empty (null) everywhere: the form starts empty, the API gives it no value,
the file shows «—» (`vitals.ts`, migration `v197_clinic_vitals_can_be_empty`). Before v197 the form saved
an empty vital as 120/80, 75, 37 and 99, and the API as 120/80, 72, 37 and 98, so an older visit
with exactly those numbers may never have been measured.

## Consent forms (#43)

- `GET/POST /clinic/patients/{id}/consents`, `POST /clinic/consents/{id}/revoke`,
  `GET /clinic/consents/{id}/pdf`, `GET /clinic/consents/{id}/signature-link`: a doctor or nurse who
  reaches the patient's record (logged: `consents`, `consent_pdf`, `signature`). Signing takes the
  pad's PNG (data URL, ≤ 1 MB, checked to be a PNG); it is stored with
  `framework.files.store_private` (PRIVATE_UPLOAD_DIR, never mounted) and the row keeps only its key.
  The clinician is recorded as witness. Withdrawing keeps the form with the date and reason.
- The PDF (Arabic, RTL, bundled Noto fonts, the signature embedded) goes through
  `printing.fallback.pdf_or_page` (a printable page where WeasyPrint's libraries are missing).
- Signed links (`media.py`, `routes/media.py`, `framework/signed.py`): `GET /clinic/media/{token}`
  sits outside the session guards (an `<img>` sends no Authorization header). The token is an
  HMAC-SHA256 over {kind, id, user, workspace, expiry} with a key derived from SECRET_KEY for this
  purpose; it lives 5 minutes (410 after, 403 if altered), and each request re-checks the user,
  the module and the user's access to the patient's record, and is logged.
- Screen: «نماذج الموافقة» in the patient chart (`components/ConsentsPanel.tsx`,
  `SignaturePad.tsx`: a `<canvas>` with pointer events, finger, pen or mouse). Migration
  `v88_clinic_consent_forms`; tests `system/erp/backend/tests/test_clinic_consents.py`.

## Medical images (#44)

- `POST /clinic/patients/{id}/images` (multipart `file`, `modality` XR/US/CT/MRI/other, optional
  `encounter_id`, `notes`): a doctor or nurse who reaches the record. At most 50 MB (read in chunks,
  413 beyond); the type comes from the bytes (JPEG, PNG, WebP, DICOM's `DICM` marker or a `.dcm`
  starting with a group-0008 tag), never from the declared type or name (415 otherwise). Stored with
  `files.store_private`; counted in the storage quota. Deleting the clinic's data once it is off deletes
  every image and signature of the shop too (`FILES` in `switching.py`); the copy has none of them.
- `GET /clinic/patients/{id}/images` (logged: `images`) returns each image with a signed link
  (`url`, 5 minutes); `GET /clinic/images/{id}/link` renews one; `DELETE /clinic/images/{id}` (the
  uploader or a doctor) removes the file and the row. Opening a link is logged again (`image`).
- Screen: «الصور الطبية» in the patient chart (`components/ImagesPanel.tsx`), opened from «الصور
  والأشعة» on an encounter card in the EMR tab (filtered to that encounter): thumbnail grid and a
  lightbox (arrows, Esc) for JPEG/PNG/WebP; DICOM shows a tile that downloads the file (no browser
  DICOM decoder is bundled). Migration `v89_clinic_images`; tests
  `system/erp/backend/tests/test_clinic_imaging.py`.

Route guards are in `guards.py` (shared by `router.py` and `routes/`); the route areas in
`routes/` are included by `router.py` under `/clinic`.

Migrations: `v79_clinic_patient_access` (tables and columns), `v79b_clinic_care_team_backfill`
(`migrate.py`: links existing records to users by exact doctor name). Tests:
`system/erp/backend/tests/test_clinic_patient_access.py`.

## Branches
Appointments, visits, prescriptions, lab orders and invoices hold the branch they were made in (`warehouse_id`, `branches.py`). A booking
or a bill with no known branch is refused; a visit, a prescription or a test never is. The bill, the medicine and the cash follow the visit's
branch. A patient's file is every branch's, a doctor sees their own visits in any of them, and the lab's queue is whole.

## Appointments
Who is free, when, and one person for one time come from `general/scheduling`. An appointment and its booking are one record in two
tables with one id, and so are a room and a stretch of a doctor's hours (`bookings.py`). The clinic's row keeps the patient, the
department, the fee and the complaint.

For one release the clinic's old columns of time and status are still written, in one place (`write_down`, which `listeners.py` calls), so the release before can come back
without losing a booking. What that release writes meanwhile is brought in when it is next looked at (`catch_up`). The release after drops
those columns, in the order written in `mizan-redesign/clinic/DESIGN.md`, section 6.
