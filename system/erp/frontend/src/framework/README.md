# Framework (frontend)

The module runtime on the app side (ADR-006):

- `types.ts`: what a module provides (`ModuleDefinition`): screens and widgets.
- `registry.ts`: collects every module's `index.ts`; `widgetComponent(id)` finds a widget.
- `settings/`: everything at `/settings`: the list that takes the menu's place, the pages as their owners declare them, one save bar,
  and the question before leaving with something unsaved. It names no module, page or setting (docs/MODULE_STANDARD.md,
  "Settings pages").
- `widgets.tsx`: the frames widgets draw in (`KpiCard`, `PanelCard`).
- `forms.tsx`: record forms as the workspace arranged them (`useRecordForm`, `RecordFormFields`,
  custom field inputs).

Menus, the home screen and the dashboard come from the backend for the role the user acts as
(`/settings/screens`, read by `useRoleScreens` in `lib/nav.ts`); the screen builder is
`features/designer`. Routes are still registered in `App.tsx`.
