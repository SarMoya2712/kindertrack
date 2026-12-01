from datetime import date
from flask import Blueprint, request, render_template, abort
from sqlalchemy import select, func, or_
from database import db
from database.models import Attendance, Child, Group, Photo
from routes.auth import login_required
from services.audit import now
from services.attendance import AttendanceError, transition, serialize, daily_counts
from services.localization import t

bp = Blueprint('journal', __name__)


def selected_date(source):
    try:
        return date.fromisoformat(source.get('date', now().date().isoformat()))
    except (ValueError, TypeError):
        abort(400)


def journal_data(source=None):
    source = request.args if source is None else source
    day = selected_date(source)
    group_id = source.get('group_id', type=int)
    if source.get('group_id') and (group_id is None or db.session.get(Group, group_id) is None):
        abort(404)
    query = source.get('q', '').strip()[:100]
    conditions = []
    if group_id is not None: conditions.append(Child.group_id == group_id)
    if query:
        pattern = '%' + query.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        conditions.append(or_(func.concat_ws(' ', Child.last_name, Child.first_name, Child.middle_name).ilike(pattern, escape='\\'), func.concat_ws(' ', Child.first_name, Child.last_name).ilike(pattern, escape='\\'), Child.id.cast(db.String) == query))
    photo = select(Photo.id).where(Photo.child_id == Child.id).order_by(Photo.id).limit(1).correlate(Child).scalar_subquery()
    rows = db.session.execute(select(Child, Attendance, photo).outerjoin(Attendance,
        (Attendance.child_id == Child.id) & (Attendance.attendance_date == day))
        .where(*conditions).order_by(Child.last_name, Child.first_name, Child.id)).all()
    return day, group_id, query, [(child, serialize(child, attendance, day), photo_id) for child, attendance, photo_id in rows]


def roster_counts(rows):
    present = sum(row['status'] == 'present' for _, row, _ in rows)
    departed = sum(row['status'] == 'checked_out' for _, row, _ in rows)
    return dict(total_children=len(rows), attended_today=present+departed,
        currently_present=present, not_arrived=len(rows)-present-departed, checked_out=departed)


@bp.get('/journal')
@login_required
def index():
    day, group_id, query, rows = journal_data()
    return render_template('journal.html', title='journal', day=day, group_id=group_id, q=query,
        rows=rows, counts=roster_counts(rows), today=now().date(),
        groups=db.session.scalars(select(Group).order_by(Group.name, Group.id)).all())


@bp.get('/api/attendance')
@login_required
def listing():
    day, _, _, rows = journal_data()
    return dict(rows=[row for _, row, _ in rows], counts=roster_counts(rows))


@bp.post('/api/attendance/<int:child_id>')
@login_required
def update(child_id):
    day = selected_date(request.form)
    try:
        # Validate roster filters before committing the attendance action.
        journal_data(request.form)
        result = transition(child_id, day, request.form.get('action'), request.form)
        _, _, _, rows = journal_data(request.form)
        result['counts'] = roster_counts(rows)
        return result
    except AttendanceError as error:
        db.session.rollback()
        return dict(message=t(error.key), status='error'), error.status


@bp.get('/api/attendance/summary')
@login_required
def summary():
    return daily_counts(now().date())
