"""Mizan's own theme (system/core/backend/app/themes/mizan/theme.json), the starting point of
`mizan theme new`. A platform test keeps it identical; MIZAN_COLORS mirrors the palette that
theme composes (app/themes/_palettes/mizan.json) so starters embed real colors (packages are
self-contained)."""
import json

MIZAN = json.loads(r"""
{
  "id": "mizan",
  "name": "ميزان",
  "name_en": "Mizan",
  "version": "1.0.0",
  "kind": "theme",
  "description": "عنابي على عاجي دافئ: هوية ميزان.",
  "palette": "mizan",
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
    "background": "#FAF6F0",
    "foreground": "#262321",
    "card": "#FFFFFF",
    "card-foreground": "#262321",
    "popover": "#FFFFFF",
    "popover-foreground": "#262321",
    "primary": "#651E2C",
    "primary-foreground": "#FAF6F0",
    "secondary": "#E7D6C1",
    "secondary-foreground": "#262321",
    "muted": "#EFE4D6",
    "muted-foreground": "#625C59",
    "accent": "#EFE4D6",
    "accent-foreground": "#651E2C",
    "destructive": "#C14E50",
    "success": "#27835C",
    "success-foreground": "#FFFFFF",
    "warning": "#C58A35",
    "warning-foreground": "#262321",
    "border": "#E6DCD2",
    "input": "#E6DCD2",
    "ring": "#651E2C",
    "chart-1": "#651E2C",
    "chart-2": "#B86B76",
    "chart-3": "#D4626E",
    "chart-4": "#27835C",
    "chart-5": "#557DA1",
    "sidebar": "#FFFFFF",
    "sidebar-foreground": "#262321",
    "sidebar-primary": "#651E2C",
    "sidebar-primary-foreground": "#FAF6F0",
    "sidebar-accent": "#EFE4D6",
    "sidebar-accent-foreground": "#651E2C",
    "sidebar-border": "#E6DCD2",
    "sidebar-ring": "#651E2C",
    "primary-hover": "#521723",
    "destructive-foreground": "#FFFFFF",
    "brand-deep": "#35151D",
    "brand-deep-foreground": "#FAF6F0",
    "brand-deep-accent": "#D4626E"
  },
  "dark": {
    "background": "#270F16",
    "foreground": "#FAF6F0",
    "card": "#35151D",
    "card-foreground": "#FAF6F0",
    "popover": "#35151D",
    "popover-foreground": "#FAF6F0",
    "primary": "#D4626E",
    "primary-foreground": "#270F16",
    "secondary": "#481D26",
    "secondary-foreground": "#FAF6F0",
    "muted": "#3D161F",
    "muted-foreground": "#BCA39B",
    "accent": "#4D1B26",
    "accent-foreground": "#FAF6F0",
    "destructive": "#FF7452",
    "destructive-foreground": "#270F16",
    "success": "#34A876",
    "success-foreground": "#270F16",
    "warning": "#E0A346",
    "warning-foreground": "#270F16",
    "border": "rgba(231, 214, 193, 0.15)",
    "input": "rgba(231, 214, 193, 0.18)",
    "ring": "#D4626E",
    "chart-1": "#D4626E",
    "chart-2": "#B86B76",
    "chart-3": "#E7D6C1",
    "chart-4": "#34A876",
    "chart-5": "#658CB2",
    "sidebar": "#1F0A11",
    "sidebar-foreground": "#FAF6F0",
    "sidebar-primary": "#D4626E",
    "sidebar-primary-foreground": "#1F0A11",
    "sidebar-accent": "#2E1018",
    "sidebar-accent-foreground": "#FAF6F0",
    "sidebar-border": "rgba(255, 255, 255, 0.08)",
    "sidebar-ring": "#D4626E",
    "primary-hover": "#DE7A85",
    "brand-deep": "#1F0A11",
    "brand-deep-foreground": "#FAF6F0",
    "brand-deep-accent": "#D4626E"
  }
}
""")
