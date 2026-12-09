# Inspector labels

2026-12-09. The advanced settings panel printed the raw setting key as the label and the raw
token as the option text, so a user working in Arabic read "shadow" next to a dropdown of
`s`, `m` and `l` and had no way to know what it changes short of trying each value.

## The rule

`system/erp/frontend/src/platform/site/studio/settingLabels.ts` holds two maps:

- `SETTING_LABELS` — one entry per setting key in the schema, with an Arabic and an English
  label. The Arabic is the source wording of the panel; the English is there because the panel
  has an English mode and printing the raw key in it is no better.
- `TOKEN_LABELS` — the tokens that read better as words: the size scale `s` / `m` / `l`
  (خفيف / متوسط / قوي) and the on/off tokens `true` / `false` (نعم / لا).

`settingLabel(field, lang)` and `tokenLabel(token, lang)` are the only readers. A key or token
that is not in a map comes back unchanged, so a new setting shows its raw name instead of an
empty label, and the panel never breaks on a value the map has not learned yet.

Adding a setting to the schema therefore needs one entry here. `settingLabels.test.ts` walks
every block type and every setting the schema offers and fails while any of them still prints
its raw key, so the entry cannot be forgotten. The same test pins the token words and the
fallback behaviour.

## Where it applies

- The advanced settings dropdowns in the studio inspector: the label above the control and the
  option text inside it. Nothing else about the control changed — same order, same select, same
  "inherit" option.
The motion settings (`animation`, `animation_speed`, `animation_delay`) are on every block, so
they were the raw keys a user met most often; they now read حركة الدخول / سرعة الحركة /
تأخير الحركة in the panel. The separate motion panel keeps its own wording, which was already
Arabic.

## What it does not do

- It does not translate the other choice tokens (`hairline`, `strong`, `brand`, `narrow`,
  `wide`, `soft`, `cover`, the surface names, and the motion panel's `quick` / `normal` /
  `slow` / `short` / `long`). They are still English words in an Arabic panel. The size scale
  and the on/off tokens were the ones that carried no meaning at all; `strong` and `soft` also
  read badly next to the size words, since `l` is already قوي. Extending `TOKEN_LABELS` is a
  one-line change per token if that wording is wanted.
- It does not relabel the content fields, the block names or the library, which already have
  their own Arabic wording.
