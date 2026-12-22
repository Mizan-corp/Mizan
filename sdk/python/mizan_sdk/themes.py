"""Mizan's own theme (system/core/backend/app/themes/mizan/theme.json), the starting point of
`mizan theme new`. A platform test keeps it identical; MIZAN_COLORS mirrors the palette that
theme composes (app/themes/_palettes/wirya.json) so starters embed real colors (packages are
self-contained)."""
import json

MIZAN = json.loads(r"""
{
  "id": "mizan",
  "name": "ميزان",
  "name_en": "Mizan",
  "version": "1.0.0",
  "kind": "theme",
  "description": "أزرق فيروزي على أبيض بارد: هوية ويريا للمتجر والإدارة.",
  "palette": "wirya",
  "fonts": {
    "body": "Manrope",
    "display": "Cormorant Garamond",
    "files": [
      {
        "ref": "manrope"
      },
      {
        "ref": "cormorant-garamond"
      },
      {
        "ref": "tajawal"
      },
      {
        "ref": "almarai"
      }
    ],
    "body_arabic": "IBM Plex Sans Arabic",
    "display_arabic": "Almarai"
  },
  "radius": "0.875rem",
  "shadows": "soft",
  "motion": "full"
}
""")

MIZAN_COLORS = json.loads(r"""
{
  "light": {
    "background": "#F1F5F8",
    "foreground": "#0D2430",
    "card": "#FFFFFF",
    "card-foreground": "#0D2430",
    "popover": "#FFFFFF",
    "popover-foreground": "#0D2430",
    "primary": "#00A8E8",
    "primary-foreground": "#00171F",
    "primary-hover": "#33BDF0",
    "secondary": "#F4F8FA",
    "secondary-foreground": "#0D2430",
    "muted": "#F4F8FA",
    "muted-foreground": "#475A64",
    "accent": "#E0F3FB",
    "accent-foreground": "#007EA7",
    "destructive": "#B42318",
    "destructive-foreground": "#FFFFFF",
    "success": "#12805C",
    "success-foreground": "#FFFFFF",
    "warning": "#B45309",
    "warning-foreground": "#FFFFFF",
    "border": "#D5E0E6",
    "input": "#D5E0E6",
    "ring": "#007EA7",
    "chart-1": "#00A8E8",
    "chart-2": "#007EA7",
    "chart-3": "#12805C",
    "chart-4": "#B45309",
    "chart-5": "#475A64",
    "sidebar": "#FFFFFF",
    "sidebar-foreground": "#0D2430",
    "sidebar-primary": "#007EA7",
    "sidebar-primary-foreground": "#FFFFFF",
    "sidebar-accent": "#E0F3FB",
    "sidebar-accent-foreground": "#00171F",
    "sidebar-border": "#D5E0E6",
    "sidebar-ring": "#00A8E8",
    "brand-deep": "#00171F",
    "brand-deep-foreground": "#FFFFFF"
  },
  "dark": {
    "background": "#00121A",
    "foreground": "#E3EEF3",
    "card": "#001E29",
    "card-foreground": "#E3EEF3",
    "popover": "#001E29",
    "popover-foreground": "#E3EEF3",
    "primary": "#00A8E8",
    "primary-foreground": "#00171F",
    "primary-hover": "#33BDF0",
    "secondary": "#002735",
    "secondary-foreground": "#E3EEF3",
    "muted": "#002735",
    "muted-foreground": "#A3B9C3",
    "accent": "#002F42",
    "accent-foreground": "#33BDF0",
    "destructive": "#FF8A80",
    "destructive-foreground": "#00171F",
    "success": "#4CD39B",
    "success-foreground": "#00171F",
    "warning": "#F5B454",
    "warning-foreground": "#00171F",
    "border": "#12394A",
    "input": "#22506A",
    "ring": "#5CCBF5",
    "chart-1": "#00A8E8",
    "chart-2": "#5CCBF5",
    "chart-3": "#4CD39B",
    "chart-4": "#F5B454",
    "chart-5": "#A3B9C3",
    "sidebar": "#000F15",
    "sidebar-foreground": "#E3EEF3",
    "sidebar-primary": "#33BDF0",
    "sidebar-primary-foreground": "#00171F",
    "sidebar-accent": "#002A45",
    "sidebar-accent-foreground": "#E3EEF3",
    "sidebar-border": "#12394A",
    "sidebar-ring": "#33BDF0",
    "brand-deep": "#000F15",
    "brand-deep-foreground": "#E3EEF3"
  }
}
""")
