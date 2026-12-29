-- The nightly job closed a shift left open at its expected cash, as if someone had counted it and found it right.
-- Those figures are taken back; a manager can enter the count (pos/uncounted.py). Only the shifts the job closed,
-- known by its own mark: the note it always began with, on a shift nobody is named as closing. The figures stay in
-- the shift's notes and the activity log. A next shift opened on one of them keeps its opening cash.
SET LOCAL lock_timeout = '3s';
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS counted_at timestamptz;
ALTER TABLE shifts ADD COLUMN IF NOT EXISTS counted_by uuid REFERENCES users(id) ON DELETE SET NULL;

WITH made_up AS (
    SELECT id, tenant_id, closing_balance, next_day_drawer, difference FROM shifts
     WHERE status = 'closed' AND closed_by IS NULL AND closing_balance IS NOT NULL
       AND notes LIKE 'إغلاق آلي بواسطة محرك الأتمتة (Z-Report Auto Cutover) — %'
       FOR UPDATE
), taken_back AS (
    UPDATE shifts s SET closing_balance = NULL, next_day_drawer = NULL, difference = NULL,
           notes = s.notes || ' — كان مسجَّلًا كأنه معدود: ' || m.closing_balance || ' ج.م، والمتروك للوردية التالية: '
                   || COALESCE(m.next_day_drawer, 0) || ' ج.م. أُلغي الرقمان لأن الدرج لم يُعدّ.'
      FROM made_up m WHERE s.id = m.id AND s.tenant_id = m.tenant_id
)
INSERT INTO audit_log (id, tenant_id, entity_type, entity_id, action_type, user_name, details, reason)
SELECT gen_random_uuid(), tenant_id, 'shift', id, 'count_taken_back', 'Mizan',
       jsonb_build_object('closing_balance', closing_balance::text, 'next_day_drawer', next_day_drawer::text,
                          'difference', difference::text)::text,
       'الوردية أُغلقت آليًا من غير عدّ، فأُلغي العدّ المسجَّل لها'
  FROM made_up;
