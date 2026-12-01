"""Manual attendance. Child row locks serialize all daily transitions and edits."""
from datetime import datetime, timezone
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
    return dict(check_in_at=row.check_in_at.isoformat() if row.check_in_at else None,
                check_out_at=row.check_out_at.isoformat() if row.check_out_at else None,
                version=row.version, amount=str(row.amount)) if row else None


def serialize(child, row, day, moment=None):
    moment = moment or now()
    arrival = row.check_in_at if row else None
    departure = row.check_out_at if row else None
    seconds = None
    # Open historical attendance has no known duration.
    if arrival and (departure or day == moment.date()):
        seconds = max(0, int(((departure or moment)-arrival).total_seconds()))
    return dict(child_id=child.id, status='checked_out' if departure else 'present' if row else 'not_arrived',
        check_in=arrival.astimezone(ZONE).strftime('%H:%M:%S') if arrival else None,
        check_out=departure.astimezone(ZONE).strftime('%H:%M:%S') if departure else None,
        check_in_local=arrival.astimezone(ZONE).strftime('%Y-%m-%dT%H:%M:%S') if arrival else '',
        check_out_local=departure.astimezone(ZONE).strftime('%Y-%m-%dT%H:%M:%S') if departure else '',
        duration_seconds=seconds, version=row.version if row else 0, active=child.status == 'active')


def daily_counts(day):
    total = db.session.scalar(select(func.count(Child.id)))
    attended, present, checked_out = db.session.execute(select(func.count(Attendance.id),
        func.count(Attendance.id).filter(Attendance.check_out_at.is_(None)),
        func.count(Attendance.id).filter(Attendance.check_out_at.is_not(None)))
        .where(Attendance.attendance_date == day)).one()
    return dict(total_children=total, attended_today=attended, currently_present=present,
                not_arrived=total-attended, checked_out=checked_out)


def parse_local(value, day):
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.tzinfo is not None or stamp.date() != day:
            raise ValueError()
        return stamp.replace(tzinfo=ZONE).astimezone(timezone.utc)
    except (ValueError, TypeError):
        raise AttendanceError('attendance_invalid_time', 422) from None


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
        if not 3 <= len(reason) <= 500 or day > today:
            raise AttendanceError('attendance_reason_required', 422)
        arrival = parse_local(values.get('check_in', ''), day)
        departure = parse_local(values['check_out'], day) if values.get('check_out') else None
        if arrival > moment or (departure and (departure < arrival or departure > moment)):
            raise AttendanceError('attendance_invalid_time', 422)
        if row is None:
            row = Attendance(child_id=child_id, attendance_date=day, amount=child.attendance_price,
                             created_at=moment, version=1)
            db.session.add(row)
        else:
            row.version += 1
        row.check_in_at, row.check_out_at = arrival, departure
        audit_action = 'attendance_corrected'
    else:
        if day != today:
            raise AttendanceError('attendance_readonly')
        if action == 'check_in':
            if row or child.status != 'active':
                raise AttendanceError('attendance_invalid_transition')
            row = Attendance(child_id=child.id, attendance_date=day, check_in_at=moment,
                created_at=moment, amount=child.attendance_price, version=1)
            db.session.add(row)
        elif action == 'check_out':
            if row is None or row.check_out_at is not None or row.check_in_at is None or row.check_in_at > moment:
                raise AttendanceError('attendance_invalid_transition')
            row.check_out_at, row.version = moment, row.version+1
        else:
            raise AttendanceError('invalid_form', 422)
        audit_action = 'attendance_' + action
        reason = None
    db.session.flush()
    record(audit_action, child_id, entity_type='attendance', entity_id=row.id,
        old_value=before, new_value=snapshot(row), details={'date':day.isoformat(), **({'reason':reason} if reason else {})})
    db.session.flush()
    result = serialize(child, row, day)
    counts = daily_counts(day)
    db.session.commit()
    return dict(row=result, counts=counts)
