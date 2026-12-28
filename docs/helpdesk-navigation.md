# Reaching the Help Desk from the ERP

2026-12-09. A visitor's service request from a Studio page landed in Help Desk correctly
(ENQ-97DEAF6952), and the owner could not find the screen that holds it. The only way in was
typing `/helpdesk`.

## What changed

The screen is in the left navigation, which the backend builds from the activity's layout. A tile
was also added to the grid of apps in the header; that grid was removed on 2026-12-28, because
every tile opened a screen the menu already has.

## The left navigation

That list is not static either. `/settings/screens` resolves the acting role's menu from the
workspace's saved role layout, else the activity's layout, else `general`'s, and then keeps only
screens of installed modules the role may open.

Before this change a menu also decided what was reachable: five activity layouts placed
`helpdesk.catalog` in their own menus (general, consulting, maintenance, property, salon) and
nineteen never did (construction, electrical, food, gym, healthcare, hotel, logistics,
manufacturing, paint, pharmaceuticals, pharmacy, plumbing, restaurant, retail, school, tiles,
travel, warehousing, wholesale), and a workspace whose saved role layout predated the install
hid the screen even where the activity placed it.

The resolver now says a menu arranges and renames screens; it never hides an installed module
(`app/framework/screens.py`). After the menu is resolved, any screen of an installed module the
role may open that no group placed is appended to it, once:

- into the group the screen declares on its manifest entry. The Help Desk declares
  `"group": {"id": "helpdesk", "label": "الخدمات والدعم"}`, so it appears under الخدمات والدعم
  wherever that group is missing, and inside the activity's own group where it already exists;
- else into one shared `extra` group labelled وحدات إضافية, the wording the API already used for
  community modules, rather than a new group per module.

The role's home is exempt, because the shell already features it, and a path already in the menu
is never added twice. Installation and permission still decide visibility: a workspace without
the module, or a role without `helpdesk:view`, never sees the entry.

## Tests

- `system/core/backend/tests/test_menu_placement.py` pins the rule: an activity that places the
  screen keeps its own group, an activity that never placed it still shows it, a saved role
  layout that predates the install does not hide it, a screen with no declared group lands in the
  shared fallback, nothing appears twice, the home is left to the shell, an uninstalled module or
  a forbidden screen is not added, and the output still fits the response schema.
