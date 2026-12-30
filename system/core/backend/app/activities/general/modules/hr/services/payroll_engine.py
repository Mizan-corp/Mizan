"""
payroll_engine.py — Full payroll calculation matching the Qt موظفين system.
Logic ported directly from models.py PayrollCalculator.calculate_payroll()

The rules that used to be fixed (Friday weekend, the 5 am day rollover, 4 paid leave days a month,
26 days a month) are the workspace's HR settings (`SETTINGS`, today's values as defaults; HR-12). An
employee's hours are only ever the shop's: with no shift, a day is one day's pay. Money is Decimal end to end, rounded to the
piastre (half up) only where a figure is stored; hours and minutes stay numbers of hours.
"""
import calendar
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.platform.tenancy import clock

CENT = Decimal("0.01")
RATE = Decimal("0.0001")
ZERO = Decimal("0")

# The HR settings, with their defaults (what used to be hard-coded) and bounds. The schema
# (schemas.HRSettingsValues) refuses anything else; a bad value stored before settings were typed
# falls back to the default. The deduction rules have none (None = the shop set no rule): lateness, early
# leave and a missing punch are then shown and paid, never deducted. Nor has the default shift.
SETTINGS: dict[str, dict] = {
    # Whether the shop records attendance at all. False: every salary is paid whole (services/full_salary.py).
    # None: the shop hasn't said. It is asked before the first month these decide (payroll.unanswered).
    "records_attendance": {"default": None, "type": bool},
    "days_in_month": {"default": None, "type": int, "min": 1, "max": 31},
    # Leave days a month paid as a full shift; more are unpaid.
    "paid_leave_days": {"default": None, "type": int, "min": 0, "max": 31},
    "grace_period_minutes": {"default": None, "type": int, "min": 0, "max": 240},
    "late_penalty_multiplier": {"default": None, "type": Decimal, "min": 0, "max": 10},
    "missing_checkout_penalty_hours": {"default": None, "type": Decimal, "min": 0, "max": 24},
    "apply_missing_checkout_penalty": {"default": False, "type": bool},
    "overtime_enabled": {"default": True, "type": bool},
    "weekend_paid": {"default": True, "type": bool},
    # Python's weekday: Monday 0 … Sunday 6 (Friday 4).
    "weekend_day": {"default": 4, "type": int, "min": 0, "max": 6},
    # A punch before this hour belongs to the day before (a night shift's check-out).
    "day_start_hour": {"default": 5, "type": int, "min": 0, "max": 12},
    # The shift of an employee without one, "HH:MM" (a whole hour, "9", in rows saved before minutes counted).
    "default_shift_start_hour": {"default": None, "type": "clock"},
    "default_shift_end_hour": {"default": None, "type": "clock"},
}
# What only the shop can say: an answer, changed but never taken back.
ANSWERS = ("records_attendance", "days_in_month", "paid_leave_days")
# The deduction rules and the default shift: the shop may empty them again.
MAY_BE_EMPTY = {k for k, rule in SETTINGS.items() if rule["default"] is None} - set(ANSWERS)


def _money(value) -> Decimal:
    return Decimal(str(value or 0))


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def effective_settings(stored: dict | None) -> dict:
    """Every HR setting, typed, from the stored key/value rows; a missing or bad value is the default."""
    stored = stored or {}
    out = {}
    for key, spec in SETTINGS.items():
        raw, default = stored.get(key), spec["default"]
        if spec["type"] is bool:
            out[key] = default if raw is None else str(raw).strip().lower() in ("true", "1", "yes")
            continue
        if spec["type"] == "clock":
            minutes = clock_minutes(str(raw)) if raw else None
            out[key] = default if minutes is None else f"{minutes // 60:02d}:{minutes % 60:02d}"
            continue
        try:
            value = Decimal(str(raw)) if raw is not None else None
        except ArithmeticError:
            value = None
        if value is None or not value.is_finite() or value < spec["min"] or value > spec["max"]:
            value = default
        out[key] = value if value is None else spec["type"](value)
    return out


def to_local(dt):
    """Return naive local datetime. DB stores Cairo time as UTC-marked — strip timezone only."""
    if dt is None:
        return None
    if hasattr(dt, 'tzinfo') and dt.tzinfo is not None:
        # Strip timezone — times are already in local Cairo time stored with UTC marker
        return dt.replace(tzinfo=None)
    return dt


CLOCK = re.compile(r"(?<![\d:.])(\d{1,2})(?:[:.](\d{2})(?::\d{2})?)?(?![:.]?\d)")
BETWEEN = re.compile("الى|إلى|[-–—]")
MORNING = re.compile(r"صباح|(?<![^\W\d])ص(?!\w)|(?<![a-z])a\.?m(?![a-z])", re.IGNORECASE)
MIDNIGHT_OR_NOON = re.compile(r"مساء|(?<![^\W\d])م(?!\w)")
EVENING = re.compile(r"مساء|(?<![^\W\d])م(?!\w)|(?<![a-z])p\.?m(?![a-z])", re.IGNORECASE)


def clock_minutes(written: str) -> int | None:
    """Minutes after midnight of a written time ('9', '09:30', '5:30 مساءً', '6 pm', '24:00'); None if it says none."""
    found = CLOCK.search(written)
    if not found:
        return None
    hour, minute = int(found[1]), int(found[2] or 0)
    if minute > 59 or hour * 60 + minute > 24 * 60:
        return None
    if hour == 12 and MIDNIGHT_OR_NOON.search(written):  # «12 مساءً» is said for both: not guessed
        return None
    if hour <= 12 and EVENING.search(written):
        hour = hour % 12 + 12
    elif hour <= 12 and MORNING.search(written):
        hour %= 12
    return hour % 24 * 60 + minute


def default_shift_of(cfg: dict) -> tuple[int, int] | None:
    """The shift the shop set for employees without one; None when it set none."""
    start, end = cfg["default_shift_start_hour"], cfg["default_shift_end_hour"]
    return None if start is None or end is None else (clock_minutes(start), clock_minutes(end))


def parse_shift(shift_str: str, shifts_map: dict = None, default: tuple[int, int] | None = None) -> tuple[int, int] | None:
    """A shift's start and end, in minutes after midnight, from the id or name of one in the shifts list or from
    written times: '11:30-23:00', '9-21', '11 صباحاً الى 11 مساءً'. `default` (the workspace's default shift) when
    the string says nothing usable. None: the shop set no hours, and none are made up for it.
    """
    if not shift_str:
        return default
    for shift in (shifts_map or {}).values():
        if shift_str in (str(shift.get('id')), shift.get('name')):
            shift_str = f"{shift.get('start_time')}-{shift.get('end_time')}"
            break
    times = list(CLOCK.finditer(shift_str))
    if len(times) < 2:
        return default
    between = BETWEEN.search(shift_str, times[0].end(), times[1].start())
    at = between.start() if between else times[1].start()
    start, end = clock_minutes(shift_str[:at]), clock_minutes(shift_str[at:])
    return default if start is None or end is None else (start, end)


def employee_shift(employee: dict, shifts_map: dict | None) -> str:
    """The shift an employee works: the shift chosen from the shifts list (`shift_id`), else the
    schedule typed on the employee ("09:00-17:00")."""
    shift = (shifts_map or {}).get(employee.get('shift_id')) if employee.get('shift_id') else None
    if shift and shift.get('start_time') and shift.get('end_time'):
        return f"{shift['start_time']}-{shift['end_time']}"
    return employee.get('shift_schedule', '') or ''


def not_counted(days: list[dict] | None, settings: dict, ignore_lateness: bool = False) -> dict | None:
    """What the shop's own rules would count and can't, for an employee who attended with no shift: overtime and
    lateness have no hour to start from, and a missed punch's hours have no price. None: nothing to say."""
    attended = [d for d in days or [] if d.get('no_shift') and (d.get('check_in') or d.get('check_out'))]
    if not attended:
        return None
    cfg = effective_settings(settings)
    parts = {"overtime": cfg["overtime_enabled"],
             "lateness": cfg["late_penalty_multiplier"] is not None and not ignore_lateness,
             "missed_punches": sum(1 for d in attended if d.get("punch_not_deducted"))}
    return parts if any(parts.values()) else None


def away_all_day(day: dict) -> date | None:
    """The date of a leave or an errand recorded with no time on it, as the form and the attendance file allow; None for
    any other day."""
    on = day.get('work_date')
    if day.get('status') not in ('leave', 'mission') or day.get('check_in') or day.get('check_out') or not on:
        return None
    return on if isinstance(on, date) else date.fromisoformat(str(on)[:10])


def shift_minutes(start: int, end: int) -> int:
    """How long a shift is; one that ends at or before its start ends the next day."""
    return end - start if end > start else 24 * 60 - start + end


def in_hours(minutes: float) -> int | float:
    """Minutes as the hours shown: 8, 7.5."""
    return round(minutes / 60, 2) if minutes % 60 else int(minutes // 60)


def _midnight(moment: datetime) -> datetime:
    return moment.replace(hour=0, minute=0, second=0, microsecond=0)


def shift_worked(arrived: datetime, start: int, end: int) -> tuple[datetime, datetime]:
    """When the shift someone arrived for starts and ends. After midnight in a night shift, it's the one that
    started the evening before."""
    day = _midnight(arrived)
    if start > end and arrived < day + timedelta(minutes=end):
        day -= timedelta(days=1)
    starts = day + timedelta(minutes=start)
    return starts, starts + timedelta(minutes=shift_minutes(start, end))


def setting_number(settings: dict, key: str, default: float) -> float:
    """A numeric setting; a stored value that isn't a number (saved before settings were typed)
    falls back to the default instead of breaking the run."""
    try:
        value = float(settings.get(key, default))
    except (TypeError, ValueError):
        return float(default)
    return value if value == value and value >= 0 else float(default)  # NaN or negative


def setting_flag(settings: dict, key: str, default: bool) -> bool:
    value = settings.get(key)
    if value is None:
        return default
    return str(value).strip().lower() in ('true', '1', 'yes')


def attendance_day(dt: datetime, day_start_hour: int = 5) -> date | None:
    """The working day a punch belongs to: before `day_start_hour` it is the previous day's."""
    if not dt:
        return None
    if dt.hour < day_start_hour:
        return (dt - timedelta(days=1)).date()
    return dt.date()


OVER_LIMIT = 'إجازة (تجاوز الحد'  # written on a leave beyond the paid ones, and stored with the month


def leave_over_limit(daily: list[dict] | None) -> int:
    """How many of the month's days (`daily_breakdown`) were a leave beyond the paid ones: neither attended nor a paid leave."""
    return sum(1 for d in daily or [] if d.get('status') == 'leave' and OVER_LIMIT in (d.get('note') or ''))


def calculate_payroll(employee: dict, attendances: list[dict], settings: dict,
                      shifts_map: dict, bonus=0, deduction=0, advance=0, month: str = None) -> dict:
    """
    Full payroll calculation.
    employee: dict with name, monthly_salary, shift_id / shift_schedule, ignore_lateness, max_lateness_before_overtime_cancellation
    attendances: list of dicts with check_in, check_out, status, excuse_*, shift_override, edited
    settings: dict from hr_settings table (key → stored text), read through effective_settings; the shop has
        answered `days_in_month` and `paid_leave_days` (payroll.month_basis refuses before)
    shifts_map: {id: {name, start_time, end_time}}
    month: 'YYYY-MM' string
    Money (salary, rate, deductions, pay, net) comes back as Decimal.
    """
    cfg = effective_settings(settings)
    monthly_salary = _money(employee.get('monthly_salary'))
    bonus, deduction, advance = _money(bonus), _money(deduction), _money(advance)
    days_in_month = cfg['days_in_month']
    own_shift = parse_shift(employee_shift(employee, shifts_map), shifts_map, default_shift_of(cfg))
    ignore_lateness = bool(employee.get('ignore_lateness') or False)
    max_late = employee.get('max_lateness_before_overtime_cancellation')

    grace_period = cfg['grace_period_minutes'] or 0
    late_rule = cfg['late_penalty_multiplier'] is not None
    multiplier = cfg['late_penalty_multiplier'] or ZERO
    missing_penalty_hours = float(cfg['missing_checkout_penalty_hours'] or 0)
    apply_missing_penalty = cfg['apply_missing_checkout_penalty'] and cfg['missing_checkout_penalty_hours'] is not None
    cancels_overtime = max_late is not None
    overtime_enabled = cfg['overtime_enabled']
    weekend_paid = cfg['weekend_paid']
    weekend_day = cfg['weekend_day']
    day_start_hour = cfg['day_start_hour']
    paid_leave_days = cfg['paid_leave_days']

    # With no shift, the only hours the shop set are a day's temporary shift: an hour is priced by those. With none
    # at all an hour has no price, and each day attended is one day's pay.
    priced_by = own_shift or next(filter(None, (parse_shift(a['shift_override'], shifts_map)
                                               for a in attendances if a.get('shift_override'))), None)
    shift_length = shift_minutes(*priced_by) if priced_by else None

    # Determine month range
    if month:
        year, mon = int(month.split('-')[0]), int(month.split('-')[1])
        month_start = date(year, mon, 1)
        _, last_day = calendar.monthrange(year, mon)
        month_end = date(year, mon, last_day)
    else:
        now = clock.now()  # the workspace's month and day (Africa/Cairo), not the server's
        month_start = now.date().replace(day=1)
        _, last_day = calendar.monthrange(now.year, now.month)
        month_end = now.date().replace(day=last_day)

    now = clock.now()
    end_date_for_loop = month_end if month_end < now.date() else now.date()

    # Group attendances by logical day
    grouped: dict = defaultdict(list)
    for att in attendances:
        ci = att.get('check_in')
        co = att.get('check_out')
        ref_ts = None
        if ci:
            ref_ts = to_local(ci if isinstance(ci, datetime) else datetime.fromisoformat(str(ci)))
        elif co:
            ref_ts = to_local(co if isinstance(co, datetime) else datetime.fromisoformat(str(co)))
        if ref_ts:
            day = attendance_day(ref_ts, day_start_hour)
            if day:
                grouped[day].append(att)
        elif away := away_all_day(att):  # nothing to punch: the day it was written on is the day
            if not (att['status'] == 'leave' and weekend_paid and away.weekday() == weekend_day):  # off that day anyway
                grouped[away].append(att)

    scheduled_hours = Decimal(days_in_month * shift_length) / 60 if shift_length else 0
    hourly_rate = (monthly_salary / scheduled_hours) if scheduled_hours else None

    total_hours = 0.0
    total_credited = 0.0
    paid_by_the_day = 0  # the days with no shift, each one day's pay
    hours_by_the_day = 0.0  # worked in them: shown, never priced
    total_late_min = 0
    total_early_min = 0
    total_missing_min = 0
    working_days = 0
    actual_working_days = 0
    vacation_days = 0
    leave_days_count = 0
    daily_breakdown = []

    hire_date = None
    if employee.get('hire_date'):
        try:
            hd = employee['hire_date']
            hire_date = hd if isinstance(hd, date) else date.fromisoformat(str(hd))
        except Exception:
            pass

    current_day = month_start
    while current_day <= end_date_for_loop:
        # Pre-hire
        if hire_date and current_day < hire_date:
            daily_breakdown.append({'date': current_day.isoformat(), 'status': 'pre-hire', 'note': 'قبل تاريخ التعيين',
                                     'work_hours': 0, 'late_minutes': 0, 'overtime_hours': 0})
            current_day += timedelta(days=1)
            continue

        day_items = grouped.get(current_day, [])

        if not day_items:
            # The weekly day off (the workspace's weekend day)
            if current_day.weekday() == weekend_day and weekend_paid:
                daily_breakdown.append({'date': current_day.isoformat(), 'status': 'weekend', 'note': 'عطلة أسبوعية',
                                         'work_hours': 0, 'late_minutes': 0, 'overtime_hours': 0})
                current_day += timedelta(days=1)
                continue
            # Absent
            note = 'لم يتم تسجيل حضور اليوم' if current_day == now.date() else 'غياب'
            daily_breakdown.append({'date': current_day.isoformat(), 'status': 'absent', 'note': note,
                                     'work_hours': 0, 'late_minutes': 0, 'overtime_hours': 0})
            current_day += timedelta(days=1)
            continue

        primary = day_items[0]
        status = primary.get('status', 'present')
        if status == 'regular':
            status = 'present'
        excuse_no_late = bool(primary.get('excuse_no_late', False))
        excuse_no_early = bool(primary.get('excuse_no_early', False))
        excuse_allow_ot = bool(primary.get('excuse_allow_overtime', False))
        shift_override = primary.get('shift_override')
        is_edited = any(a.get('edited', False) for a in day_items)
        edit_reason = next((a.get('edit_reason', '') for a in day_items if a.get('edit_reason')), '')

        day_shift = parse_shift(shift_override, shifts_map, own_shift)
        no_shift = day_shift is None  # nothing says when the day starts or ends, or how long it is
        s_len = 0 if no_shift else shift_minutes(*day_shift) / 60
        whole_day = punch_not_deducted = False

        # Collect all timestamps
        all_ts = []
        for item in day_items:
            for k in ('check_in', 'check_out'):
                v = item.get(k)
                if v:
                    all_ts.append(to_local(v if isinstance(v, datetime) else datetime.fromisoformat(str(v))))
        all_ts = sorted(set(all_ts))
        eff_in = all_ts[0] if all_ts else None
        eff_out = all_ts[-1] if len(all_ts) > 1 else None
        if len(all_ts) == 1 and not any(item.get('check_in') for item in day_items):
            eff_in, eff_out = None, all_ts[0]  # only the check-out was punched: not an arrival at the end of the shift
        punched_in, punched_out = eff_in, eff_out

        work_hours = 0.0
        late_mins = 0
        early_mins = 0
        missing_mins = 0
        credited = 0.0
        daily_ot = 0.0
        note_parts = []
        if edit_reason:
            note_parts.append(f'[{edit_reason}]')
        if shift_override:
            note_parts.append(f'شيفت مؤقت: {shift_override}')

        if status == 'leave':
            if leave_days_count < paid_leave_days:
                work_hours = s_len
                whole_day = no_shift
                leave_days_count += 1
                note_parts.append('إجازة مدفوعة')
            else:
                note_parts.append(f'{OVER_LIMIT} {paid_leave_days} أيام)')
        elif status == 'mission':
            work_hours = s_len
            whole_day = no_shift
            note_parts.append('مأمورية عمل')
        elif no_shift:
            if punched_in and not punched_out and current_day == now.date():
                note_parts.append('قيد العمل')
            else:
                whole_day = True
                if punched_in and punched_out:
                    work_hours = (punched_out - punched_in).total_seconds() / 3600
                else:
                    note_parts.append('لم يسجل خروج' if punched_in else 'لم يسجل دخول')
                    punch_not_deducted = apply_missing_penalty and not is_edited
        else:
            # Handle missing check-in
            if not eff_in and eff_out and not is_edited:
                shift_start = _midnight(eff_out) + timedelta(minutes=day_shift[0])
                if day_shift[0] > day_shift[1] and shift_start > eff_out:
                    shift_start -= timedelta(days=1)
                eff_in = min(shift_start, eff_out)
                if apply_missing_penalty:
                    missing_mins += int(missing_penalty_hours * 60)
                    note_parts.append(f'افتراض دخول وخصم {missing_penalty_hours:g} ساعة')
                else:
                    note_parts.append('لم يسجل دخول')

            if eff_in:
                shift_start_t, shift_end_t = shift_worked(eff_in, *day_shift)

            # Lateness
            if eff_in and status not in ('leave', 'mission'):
                if eff_in > shift_start_t:
                    raw_late = int((eff_in - shift_start_t).total_seconds() / 60)
                    if not ignore_lateness:
                        late_mins = 0 if raw_late <= grace_period else raw_late - grace_period
                    if status == 'excuse' and excuse_no_late:
                        late_mins = 0
                        note_parts.append('عذر (إلغاء التأخير)')
                    elif status == 'excuse':
                        note_parts.append('عذر')

            # Handle missing check-out
            if not eff_out and eff_in and not is_edited and status not in ('leave', 'mission'):
                if current_day == now.date() and now < (shift_end_t + timedelta(hours=2)):
                    note_parts.append('قيد العمل')
                else:
                    # As a missed check-in: the shift counts to its end, and the shop's rule is taken from it once.
                    eff_out = max(shift_end_t, eff_in)
                    if apply_missing_penalty:
                        missing_mins += int(missing_penalty_hours * 60)
                        note_parts.append(f'افتراض خروج وخصم {missing_penalty_hours:g} ساعة')
                    else:
                        note_parts.append('لم يسجل خروج')

            if eff_in and eff_out:
                work_hours = (eff_out - eff_in).total_seconds() / 3600
                # Early leave
                if eff_out < shift_end_t:
                    early_mins = int((shift_end_t - eff_out).total_seconds() / 60)
                    if status == 'excuse' and excuse_no_early:
                        early_mins = 0
                        note_parts.append('عذر (إلغاء الانصراف المبكر)')
                # Overtime
                if overtime_enabled:
                    daily_ot = max(0.0, work_hours - s_len)
                    if cancels_overtime and late_mins > max_late:
                        if not (status == 'excuse' and excuse_allow_ot):
                            daily_ot = 0.0
                            note_parts.append('إلغاء الإضافي')

                # No rule to deduct by: the time missing from the shift is paid, and the day says how much.
                if not late_rule:
                    work_hours = max(0.0, work_hours)
                    credited = max(0.0, s_len - work_hours)

        if work_hours > 0 or credited > 0 or whole_day:
            working_days += 1
            if status == 'leave':
                vacation_days += 1
            else:
                actual_working_days += 1

        if no_shift:
            paid_by_the_day += whole_day
            hours_by_the_day += work_hours
        else:
            total_hours += work_hours
        total_credited += credited
        total_late_min += late_mins
        total_early_min += early_mins
        total_missing_min += missing_mins

        daily_breakdown.append({
            'date': current_day.isoformat(),
            'check_in': punched_in.isoformat() if punched_in else None,
            'check_out': punched_out.isoformat() if punched_out else None,
            'work_hours': round(work_hours, 2),
            'credited_hours': round(credited, 2),
            'no_shift': no_shift,
            'punch_not_deducted': punch_not_deducted,
            'late_minutes': late_mins,
            'early_minutes': early_mins,
            'overtime_hours': round(daily_ot, 2),
            'status': status,
            'note': ' / '.join(note_parts) if note_parts else '',
        })
        current_day += timedelta(days=1)

    # Final calculations, in Decimal: hours become exact decimals (the days' rounded hours), the
    # money is rounded to the piastre once, where it is stored.
    overtime_hours = sum((Decimal(str(d.get('overtime_hours', 0))) for d in daily_breakdown), ZERO)
    late_hours = Decimal(total_late_min) / 60 * multiplier
    other_hours = Decimal((total_early_min if late_rule else 0) + total_missing_min) / 60
    # Without an hourly rate there is nothing here to price: no day had a shift.
    lateness_deduction = _cents((late_hours + other_hours) * (hourly_rate or ZERO))
    overtime_payment = _cents(overtime_hours * (hourly_rate or ZERO))
    bonus_days = max(0, working_days - days_in_month)
    bonus_payment = _cents(Decimal(bonus_days * shift_length) / 60 * hourly_rate if shift_length else monthly_salary * bonus_days / days_in_month)
    normal_hours = max(ZERO, Decimal(str(round(total_hours + total_credited, 6))) - overtime_hours)
    earned = monthly_salary * paid_by_the_day / days_in_month
    if scheduled_hours:
        earned += monthly_salary * normal_hours / scheduled_hours
    base_pay = min(monthly_salary, _cents(earned))
    final_salary = base_pay - lateness_deduction - deduction - advance + overtime_payment + bonus_payment + bonus

    return {
        'base_salary': monthly_salary,
        'hourly_rate': hourly_rate and hourly_rate.quantize(RATE, rounding=ROUND_HALF_UP),
        'working_days': working_days,
        'actual_working_days': actual_working_days,
        'vacation_days': vacation_days,
        'absent_days': max(0, days_in_month - working_days),
        'total_hours': round(total_hours + hours_by_the_day, 2),
        'credited_hours': round(total_credited, 2),
        'lateness_minutes': total_late_min,
        'early_leave_minutes': total_early_min,
        'missing_scan_minutes': total_missing_min,
        'lateness_deduction': lateness_deduction,
        'overtime_hours': float(overtime_hours),
        'overtime_pay': overtime_payment,
        'bonus_days': bonus_days,
        'bonus_payment': bonus_payment,
        'bonus': bonus,
        'deductions': deduction,
        'advances': advance,
        'base_pay': _cents(base_pay),
        'net_salary': _cents(max(ZERO, final_salary)),
        'shift_length': shift_length and in_hours(shift_length),
        'days_in_month': days_in_month,
        'daily_breakdown': daily_breakdown,
    }
