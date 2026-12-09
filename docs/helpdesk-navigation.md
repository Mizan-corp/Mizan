# Reaching the Help Desk from the ERP

2026-12-09. A visitor's service request from a Studio page landed in Help Desk correctly
(ENQ-97DEAF6952), and the owner could not find the screen that holds it. The only way in was
typing `/helpdesk`.

## What changed

The ERP shell has two navigation surfaces: the app switcher (the grid of app tiles behind the
launcher button in the header) and the left navigation, which the backend builds from the
activity's layout. The Help Desk had no tile in the app switcher at all, so it was reachable
only by route.

`system/erp/frontend/src/components/MizanAppLauncher.tsx` now carries a Help Desk tile:

| field | value |
| --- | --- |
| id | `helpdesk` |
| label | مكتب الخدمات والدعم |
| labelEn | Help Desk |
| to | `/helpdesk` |

The tile shows both the Arabic name and the English one, like every other app tile, and it
appears only where the Help Desk module is installed: the launcher filters tiles by the
workspace's active modules, so a workspace without the module never sees it.

## The left navigation

That list is not static. `/settings/screens` resolves the acting role's menu from the
workspace's saved role layout, else the activity's layout, else `general`'s, and then keeps
only screens of installed modules the role may open.

- `general`, `consulting`, `maintenance`, `property` and `salon` place `helpdesk.catalog` in
  their own menus, so a workspace on one of those activities shows the screen in the left
  navigation as soon as the module is installed and the role may open it.
- Nineteen activity layouts never place it: construction, electrical, food, gym, healthcare,
  hotel, logistics, manufacturing, paint, pharmaceuticals, pharmacy, plumbing, restaurant,
  retail, school, tiles, travel, warehousing, wholesale.
- A workspace that saved a role layout of its own replaces the activity's menu entirely, so a
  layout saved before the module was installed keeps the screen out of the left navigation
  even though the route works.

This change does not touch either case: placing the screen in nineteen activity layouts, or
deciding what a saved layout is allowed to hide, is a navigation design call rather than a
tile. The app switcher gives the owner a way in today.

## Test

`MizanAppLauncher.test.tsx` pins the tile: it exists once, its two labels are the Arabic and
English names, and it points at `/helpdesk`. It also renders the launcher with the module
installed and asserts the tile's link resolves to `/helpdesk`.
