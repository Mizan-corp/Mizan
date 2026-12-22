# Inspector labels

2026-12-09. The advanced settings panel printed the raw setting key as the label and the raw
token as the option text, so a user working in Arabic read "shadow" next to a dropdown of
`s`, `m` and `l` and had no way to know what it changes short of trying each value.

## The rule

`system/erp/frontend/src/platform/site/studio/settingLabels.ts` holds two maps:

- `SETTING_LABELS` — one entry per setting key in the schema, with an Arabic and an English
  label. The Arabic is the source wording of the panel; the English is there because the panel
  has an English mode and printing the raw key in it is no better.
- `TOKEN_LABELS` — every token a choice list can carry: the size scale `s` / `m` / `l`
  (خفيف / متوسط / قوي), the on/off tokens `true` / `false`, the spacing scale, alignment,
  width, the surface names, borders, background fit, hover, text variants, motion, and the
  bounded icon set. No token reaches an Arabic panel in English.
- `FIELD_TOKEN_LABELS` — the few tokens that mean something different in one setting than
  they do everywhere else. A border's `strong` is a thick line (عريض) while the size scale's
  `l` is قوي; a border's `hairline` is a thin line (رفيع); `content_width` `full` is كامل
  where `max_width` `full` is كامل العرض.

`settingLabel(field, lang)` and `tokenLabel(token, lang, field?)` are the only readers. A key
or token that is not in a map comes back unchanged, so a new setting shows its raw name
instead of an empty label, and the panel never breaks on a value the map has not learned yet.

Adding a setting, a token or an icon therefore needs one entry here. `settingLabels.test.ts`
walks every block type and fails while any setting still prints its raw key, and again while
any token a dropdown can show has no Arabic label, so neither can be forgotten. It also pins
the per-setting wording, the token words and the fallback behaviour.

Numbers are the one value left alone: a columns count or a heading level reads the same in
both languages.

## Where it applies

- The advanced settings dropdowns in the studio inspector: the label above the control and the
  option text inside it. Nothing else about the control changed — same order, same select, same
  "inherit" option.
The motion settings (`animation`, `animation_speed`, `animation_delay`) are on every block, so
they were the raw keys a user met most often; they now read حركة الدخول / سرعة الحركة /
تأخير الحركة in the panel. The separate motion panel keeps its own wording, which was already
Arabic.

## What it does not do

- It does not relabel the content fields, the block names or the library, which already have
  their own Arabic wording. The icon picker inside the icon-list content editor still shows
  the icon names in English; the icon setting dropdown in the inspector reads them in Arabic.
