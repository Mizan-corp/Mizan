# Mizan ERP — Design System & Visual Canon

The default look is **Mizan's own identity**: Oxblood Burgundy (`#651E2C`) on Warm Ivory, with
a white side rail. It is Mizan's brand, never a customer's: one shop's colours are a palette that shop
picks, and a test pins the brand primary so they can't become the default.
Theme packs may replace it (section 2). Brand
background, voice and the full identity: [`developer/mizan/frontend/08-brand-identity-full.md`](developer/mizan/frontend/08-brand-identity-full.md).
Screen-level rules: [`UI_UX_GUIDELINES.md`](UI_UX_GUIDELINES.md) and [`ui-ux-kit/`](ui-ux-kit/).

## 1. Tokens, never colours

Screens never write a colour. They use the **design tokens**, the CSS variables in
`system/core/frontend/src/styles.css`, through Tailwind (`bg-background`, `text-foreground`,
`bg-card`, `border-border`, `bg-primary text-primary-foreground`, `text-muted-foreground`,
`bg-sidebar`…). A workspace's theme sets the tokens, so every screen follows it (section 2).

| Token | Purpose | Mizan theme, light | dark |
|---|---|---|---|
| `background` / `foreground` | Page and its text | `#FAF6F0` / `#262321` | `#270F16` / `#FAF6F0` |
| `card` / `card-foreground` | Cards, tables, dialogs (`popover` too) | `#FFFFFF` / `#262321` | `#35151D` / `#FAF6F0` |
| `primary` / `primary-foreground` | The one main action, active states, brand | `#651E2C` / `#FAF6F0` | `#D4626E` / `#270F16` |
| `primary-hover` | A primary button or link under the pointer | `#521723` | `#DE7A85` |
| `secondary`, `muted`, `accent` (+ `-foreground`) | Quiet surfaces, hovers, selected rows | `#E7D6C1`, `#EFE4D6`, `#EFE4D6` | `#481D26`, `#3D161F`, `#4D1B26` |
| `muted-foreground` | Labels, help, metadata | `#625C59` | `#BCA39B` |
| `destructive`, `success`, `warning` | Status: refused/overdue, done/paid, waiting/expiring | `#C14E50`, `#27835C`, `#C58A35` | `#FF7452`, `#34A876`, `#E0A346` |
| `border`, `input`, `ring` | Lines, fields, focus ring | `#E6DCD2`, `#E6DCD2`, `#651E2C` | `rgba(231, 214, 193, 0.15)`, `rgba(231, 214, 193, 0.18)`, `#D4626E` |
| `sidebar`, `sidebar-foreground`, `sidebar-primary`, `sidebar-accent`, `sidebar-border`, `sidebar-ring` | The side rail | `#FFFFFF`, `#262321`, `#651E2C`, `#EFE4D6`, `#E6DCD2`, `#651E2C` | `#1F0A11`, `#FAF6F0`, `#D4626E`, `#2E1018`, `rgba(255, 255, 255, 0.08)`, `#D4626E` |
| `brand-deep` / `brand-deep-foreground` | The deep brand surface: the login page's cover panel | `#35151D` / `#FAF6F0` | `#1F0A11` / `#FAF6F0` |
| `brand-deep-accent` | A highlight on that deep surface (the shop's name on the cover) | `#D4626E` | `#D4626E` |
| `chart-1` … `chart-5` | Charts, in order | `#651E2C`, `#B86B76`, `#D4626E`, `#27835C`, `#557DA1` | `#D4626E`, `#B86B76`, `#E7D6C1`, `#34A876`, `#658CB2` |

- The default theme composes `system/core/backend/app/themes/_palettes/mizan.json`; `styles.css`
  carries the same values as the fallback used before a theme pack loads, and a test compares the
  two. Where these values and the brand spec differ (page ivory `#FAF6F0` for `#F5EBDD`, dark page
  `#270F16`, dark primary `#D4626E`), these win: they are the palette the product shipped with.
- **Burgundy is the brand, red is danger.** `destructive` is a lighter, clearer red than the
  primary in light mode and an orange red against the rose primary in dark mode, and a destructive
  action always says what it does in words.
- **A public shop site never inherits Mizan's burgundy.** A site that follows its workspace takes
  the workspace's theme or picked palette; on the default theme with no palette picked it wears the
  `azure` palette (`SITE_PALETTE` in `app/platform/themes/service.py`).
- The Mizan mark (`--mizan-mark-1…4`) is a logo: it keeps the brand burgundy in every theme, with a
  lighter set on deep surfaces and in dark mode.
- `primary-hover` is a token, not an opacity trick: a primary button hovers through
  `hover:bg-primary-hover`. Do not write `hover:bg-primary/90`.
- The brand names (`oxblood`, `merlot`, `rose`, `rose-coral`, `ivory`, `sand`, `charcoal`)
  are aliases of the tokens, so a screen that still names them follows the workspace theme.
  New work uses the token names directly.
- On a deep surface (`brand-deep`, the login cover) text uses `brand-deep-foreground`, never the
  light-surface text tokens.
- Status colours keep their meaning in every theme: a theme may tint them, never swap them.
- Status is a dot and a word, never colour alone.

## 2. Themes (ADR-010 D3)

A workspace has **one theme pack**, chosen by its admin (module centre → المظاهر, permission
`themes.manage`), seen by everyone in it, its login page and its printed invoices included. A
theme sets the tokens for light and dark, the fonts, the corner radius, the shadows and the
motion. Users choose only what is theirs, on their device: dark mode, layout and density.

- **Where themes come from**: Mizan's six (`system/core/backend/app/themes/`: mizan, slate, cobalt,
  emerald, amber, monokai, the default being *mizan*), the activity's
  (`activities/<activity>/themes/`), and signed theme packages from developers.
- **Checked before use** (`theme_problems` in `app/framework/manifest.py`): known tokens only,
  `#hex` / `rgb()` / `oklch()` values, and readable contrast (4.5 for text on background, card
  and sidebar; 3 for the other pairs). A new theme must pass the same checks.
- **Applied by** `system/core/frontend/src/lib/theme.ts`: the tokens become variables on
  `html[data-theme="workspace"]` (and `html.dark[…]`), with `@font-face`, `--radius`, the
  shadow preset and `data-motion`.

## 3. Typography

- **Interface:** IBM Plex Sans Arabic for Arabic, Manrope for Latin (`--font-sans`, which a
  theme's `fonts.body` and `fonts.body_arabic` replace). The default theme keeps exactly that
  pair, because the approved shell mockup was rendered in IBM Plex Sans Arabic.
- **Display headings** (`.font-display`): Noto Naskh Arabic in Arabic, Cormorant Garamond in
  English (a theme's `fonts.display` replaces them).
- **Numbers:** always Western digits (`ar-EG-u-nu-latn`), tabular and isolated from the Arabic
  text around them (`.num`); codes and ids in `.code` / `font-mono` (IBM Plex Mono).
- **Hierarchy:** page title `text-xl sm:text-2xl font-bold text-foreground`; section
  `text-base sm:text-lg font-bold`; body and tables `text-sm`; metadata `text-xs text-muted-foreground`.
- Mixed scripts: an English id, email or code inside Arabic text sits in its own
  `dir="ltr"` isolated span (`inline-block` or `<bdi>`), so punctuation stays in place.

## 4. Shape, depth, density and motion

- **Radius:** one base, `--radius` (Mizan: 0.875rem); `rounded-sm…4xl` scale from it.
- **Shadows:** presets `flat`, `soft` (default), `raised`, chosen by the theme; content is
  separated by lines and space before shadows.
- **Density:** `compact` (default, for all-day work) or `comfortable` (`data-density`); a theme
  may suggest one, the user's choice wins.
- **Motion:** short and purposeful; `data-motion="reduced"` or `"none"` from the theme, and the
  system's *reduce motion* setting, always honoured.

### Lists on a phone

A list is a table where the table fits and two lines a record where it doesn't
(`@/components/app/list`: `ResponsiveList` with `ListRows` and `ListRow`; it measures its own width).

- First line: the name, cut at its end only when it is long, and the number the list is read for.
  Second line: quiet details, then the status or one `RowAction`.
- One strong colour a row at most, for what needs someone (money still owed). The normal case
  («مدفوع», «خالص») is plain grey words, with no badge.
- No «…» on the row: tapping it opens the record, where all its actions are.
- A list in time order goes under its days (`dayHeading`), so a row says only the hour.
- Above it, `ListSummary` (one or two numbers) instead of cards, and `ListFilters`.
- What the list is read for goes in `e2e/browser/test_phone_lists.py`, which fails when it is off
  the side of a 390 px screen.

## 5. Iconography

- Exclusively `lucide-react`; a theme or module names icons by their lucide name
  (`CalendarCheck`).
- Never use emojis as functional application icons.
- Standard sizes: `14px` (`size-3.5`), `16px` (`size-4`), `20px` (`size-5`); arrows and chevrons
  that point "forward" flip in RTL (`rtl:-scale-x-100`).

## 6. Where each look applies

| Surface | Look |
|---|---|
| The ERP (`system/`) | The workspace's theme |
| The owner panel, the admin panel | Mizan's own tokens (the admin panel is English, LTR) |
| The website and the developer platform | The warm editorial brand palette directly (`#651E2C`, `#FAF6F0`, `#E7D6C1`…); the developer platform is English (LTR) by default with Arabic on request |

## 7. Known debt: module palettes that are not tokens

Section 1 says tokens, never colours. Two things under `system/erp/frontend/src/activities` still
break that rule, on purpose, and are listed here so the next reader knows it was decided rather
than missed.

**The facility-management module carries its own palette.** It is a standalone healthcare app with
its own shell and eleven screens, and it names a slate and a navy directly instead of using tokens:
about 1,000 slate literals (`#0F172A`, `#334155`, `#64748B`, `#CBD5E1`, `#E2E8F0`, `#F8FAFC`,
`#F1F5F9`, `#475569`, `#94A3B8`) and about 230 navy (`#1E3A8A`, `#1E40AF`, `#2563EB`). Mapping them
to theme tokens re-hues every screen in the module, which is a design decision for a module the
workspace does not currently run, not a mechanical sweep. Files:

- `healthcare/modules/facility_management/FacilityManagementPage.tsx`
- `healthcare/modules/facility_management/components/AppShell.tsx`
- `healthcare/modules/facility_management/screens/Screen01_Dashboard.tsx` … `Screen11_FacilitySettings.tsx` (eleven screens)
- `healthcare/modules/healthcare_clinic/components/StandaloneModuleView.tsx` (one link)
- `general/modules/finance/components/CategoriesVendorsWorkspace.tsx` (the navy in the category colour list, see below)

**Not debt, on purpose.** The finance category swatches
(`general/modules/finance/components/CategoriesVendorsWorkspace.tsx`) are colour values a user picks
and the app stores per category, so they are data, not styling. The kitchen display
(`restaurant/modules/kitchen_display/KitchenDisplayPage.tsx`) is a deliberately dark screen with red,
green and amber tints on the tickets that show late versus ready; its ground and surfaces are part
of that screen's design.

A decorative red or rose in a module comes from the token set, never from a literal: outside the
tokens, red means error, destructive and late.
