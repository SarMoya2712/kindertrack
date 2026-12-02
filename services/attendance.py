"""Manual attendance. Child row locks serialize all daily transitions and edits."""
from datetime import timezone
from zoneinfo import ZoneInfo
from sqlalchemy import select, func
from database import db
from database.models import Child, Attendance
from services.audit import now, record

ZONE = ZoneInfo('Asia/Tashkent')


class AttendanceError(ValueError):
    def __init__(self, key, status=409):
        self.key, self.status = key, status
        super().__init__(key)


def snapshot(row):
    return dict(status=row.status, arrival_at=row.arrival_at.isoformat() if row.arrival_at else None,
                version=row.version, amount=str(row.amount)) if row else dict(status='unmarked')


def serialize(child, row, day, moment=None):
    arrival = row.arrival_at if row and row.status == 'present' else None
    return dict(child_id=child.id, status=row.status if row else 'unmarked',
        check_in=arrival.astimezone(ZONE).strftime('%H:%M:%S') if arrival else None,
        version=row.version if row else 0, active=child.status == 'active')


def daily_counts(day):
    total = db.session.scalar(select(func.count(Child.id)))
    attended = db.session.scalar(select(func.count(Attendance.id)).where(
        Attendance.attendance_date == day, Attendance.status == 'present'))
    return dict(total_children=total, attended_today=attended, absent=total-attended)


def transition(child_id, day, action, values):
    child = db.session.scalar(select(Child).where(Child.id == child_id).with_for_update()
        .execution_options(populate_existing=True))
    if child is None:
        raise AttendanceError('not_found_page', 404)
    row = db.session.scalar(select(Attendance).where(Attendance.child_id == child_id,
        Attendance.attendance_date == day).execution_options(populate_existing=True))
    moment = now().astimezone(timezone.utc)
    today = moment.astimezone(ZONE).date()
    if day > today:
        raise AttendanceError('attendance_reason_required', 422)
    try:
        version = int(values.get('version', -1))
    except (ValueError, TypeError):
        raise AttendanceError('attendance_conflict') from None
    if version != (row.version if row else 0):
        raise AttendanceError('attendance_conflict')
    before = snapshot(row)
    if action == 'correct':
        reason = values.get('reason', '').strip()
        if not 3 <= len(reason) <= 500:
            raise AttendanceError('attendance_reason_required', 422)
        if row is None:
            raise AttendanceError('attendance_invalid_transition')
        status = values.get('status')
        audit_action = 'attendance_corrected'
    else:
        if day != today:
            raise AttendanceError('attendance_readonly')
        if action not in ('present', 'absent'):
            raise AttendanceError('invalid_form', 422)
        if row is not None or child.status != 'active':
            raise AttendanceError('attendance_invalid_transition')
        status, reason = action, None
        audit_action = 'attendance_present' if status == 'present' else 'attendance_absent'
    if status not in ('present', 'absent'):
        raise AttendanceError('invalid_form', 422)
    if row is None:
        row = Attendance(child_id=child_id, attendance_date=day, amount=child.attendance_price,
                         created_at=moment, version=1, status=status,
                         arrival_at=moment if status == 'present' else None)
        db.session.add(row)
    else:
        if status != row.status:
            row.arrival_at = moment if status == 'present' else None
        row.status = status
        row.version += 1
    db.session.flush()
    record(audit_action, child_id, entity_type='attendance', entity_id=row.id,
        old_value=before, new_value=snapshot(row), details={'date':day.isoformat(), **({'reason':reason} if reason else {})})
    db.session.flush()
    result = serialize(child, row, day)
    counts = daily_counts(day)
    db.session.commit()
    return dict(row=result, counts=counts)
