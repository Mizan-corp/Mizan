# Mizan's themes

Theme packs every workspace can use (ADR-010 D3): one folder per theme with `theme.json`.
Activities add their own in `activities/<activity>/themes/`; developers ship signed theme packages.

## Composition: themes reference shared registries

A theme is a small manifest that composes shared building blocks by reference; it does not
duplicate font files or copy palette JSON:

```
themes/
  _fonts/                    one canonical copy per font family
    tajawal/
      font.json              family, files (weight/style), scripts, OFL license + source URLs
      tajawal-400.ttf
      tajawal-700.ttf
      OFL.txt
    …
  _palettes/                 named color token sets, each with source + license:
    amber.json               12 derived from Open Color (MIT) shades, 7
                             (amber/azure/cobalt/emerald/mizan/monokai/slate) original
                             Mizan hand-crafted palettes
    …
  amber/
    theme.json               the composition (see below)
```

```json
{
  "id": "mizan",
  "name": "ميزان",
  "name_en": "Mizan",
  "version": "1.0.0",
  "kind": "theme",
  "description": "…",
  "palette": "mizan",
  "fonts": {
    "body": "Manrope",
    "display": "Cormorant Garamond",
    "body_arabic": "Tajawal",
    "display_arabic": "Almarai",
    "files": [{"ref": "manrope"}, {"ref": "cormorant-garamond"}, {"ref": "tajawal"}, {"ref": "almarai"}]
  },
  "radius": "0.75rem",
  "shadows": "soft",
  "motion": "full"
}
```

- `palette` references `_palettes/<id>.json`; the loader expands it into the theme's `colors`.
- `fonts.files` entries are `{"ref": "<family id>"}`; the loader expands each into the family's
  plain file entries with canonical URLs `/themes/assets/fonts/<family>/<file>`.
- Family names in `fonts.body/display/body_arabic/display_arabic` are unchanged; renderers, the
  SDK and activation snapshots see the same effective theme as before the registries existed.
- Old per-pack URLs (`/themes/assets/files/<pack>/assets/<file>`) keep serving the registry's
  canonical bytes, so published site snapshots never break.
- Adding a font or palette means adding it to the registry once; any theme can then reference it.

Theme packages (developer-signed) stay self-contained: they embed their own colors and font
files and cannot reference the registries.

`app.platform.themes.service.check_file_themes()` validates the whole directory: registry
licenses and files, ref resolution, and each theme's expanded form against
`app.framework.manifest.theme_problems`.

## Shop site themes

`site/<id>/theme.json` (`"kind": "site_theme"`, ADR-021 D8) is what a shop's website wears, apart from
the ERP's own themes above. It holds tokens only, in six groups, all checked by
`framework/manifest.site_theme_problems`:

| Group | Holds |
|---|---|
| `colors` | `primary`, `ink` and `background`, plus any role the designer wants fixed (`card`, `paper`, `soft`, `foreground`, `heading`, `muted`, `border`, `link`, `ink_card`, `on_ink`, `on_ink_muted`, `on_ink_link`, `success`, `warning`, `danger`) |
| `type` | the Arabic and the Latin typeface (`platform/site/typefaces.py`), text sizes (`display` for the largest titles), the headings' weight and Latin tracking |
| `space` | gutter, page width, section padding and the gap scale |
| `shape` | corner radii |
| `depth` | shadow: `none`, `soft`, `deep`; texture of dark bands: `none`, `chips` |
| `motion` | personality: `none`, `calm`, `lively`; smooth scrolling on or off |

`platform/site/tokens.site_surfaces` works out every colour role on each of the five surfaces
(`default`, `paper`, `soft`, `ink`, `brand`). A colour the designer fixed is kept wherever it reads and
moved where it would not, so no theme can produce unreadable text. Look at a theme in the variant
gallery: `/_dev/sections?theme=<id>` prints each surface's contrast ratios.

A length is `16px`, `1.5rem` or `clamp(min, middle, max)`. Anything else is refused, so a theme can never
carry CSS of its own.
