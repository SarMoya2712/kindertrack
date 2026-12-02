from flask import Blueprint, render_template, request, send_file, flash, abort
from sqlalchemy import select, func
from database import db
from database.models import Child, Photo, Audit, Group
from routes.auth import login_required
from services.statistics import date_range, statistics, period_bounds, PERIODS, AUDIT_PERIODS
from services.localization import t
from services.audit import ACTIONS, now
from services.demographics import gender_counts
from services.attendance import daily_counts
from services.photo_storage import photo_path, PhotoError

bp = Blueprint('main', __name__)


def filters(periods=None, default='7days'):
    try: return date_range(request.args, periods, default)
    except ValueError:
        flash(t('date_invalid'), 'error')
        return date_range({}, periods, default)


@bp.get('/')
@bp.get('/statistics', endpoint='statistics')
@login_required
def dashboard():
    period, start, end = filters()
    is_statistics = request.path == '/statistics'
    group = selected_group() if is_statistics else None
    return render_template('statistics.html' if is_statistics else 'dashboard.html',
        title='statistics' if is_statistics else 'dashboard', stats=statistics(start, end, group.id if group else None),
        **(dict(stat_groups=db.session.scalars(select(Group).order_by(Group.name, Group.id)).all(),
                group_id=group.id if group else None) if is_statistics else dict()),
        daily_counts=daily_counts(now().date()), gender_counts=gender_counts(),
        period=period, start=start, end=end, periods=PERIODS)


def private_photo(filename):
    from flask import abort
    try:
        path = photo_path(filename)
    except PhotoError:
        abort(404)
    if not path.is_file(): abort(404)
    return send_file(path, mimetype='image/jpeg')


@bp.get('/media/<int:photo_id>')
@login_required
def media(photo_id):
    row = db.get_or_404(Photo, photo_id)
    return private_photo(row.filename)


@bp.get('/audit')
@login_required
def audit():
    period, start, end = filters(AUDIT_PERIODS)
    lower, upper = period_bounds(start, end)
    action = request.args.get('action', 'all')
    if action not in ACTIONS: action = 'all'
    conditions = [Audit.created_at >= lower, Audit.created_at < upper]
    if action != 'all': conditions.append(Audit.action == action)
    page = min(1000000, max(1, request.args.get('page', 1, type=int)))
    count = db.session.scalar(select(func.count(Audit.id)).where(*conditions))
    results = db.session.execute(select(Audit, Child).outerjoin(Child, Audit.child_id == Child.id)
        .where(*conditions).order_by(Audit.created_at.desc(), Audit.id.desc())
        .limit(50).offset((page-1)*50)).all()
    return render_template('audit.html', title='audit', rows=results, page=page, count=count,
        period=period, start=start, end=end, periods=AUDIT_PERIODS, audit_actions=ACTIONS, action=action)



def selected_group():
    raw = request.args.get('group_id', '')
    if not raw: return None
    if not raw.isascii() or not raw.isdigit() or len(raw) > 10: abort(404)
    return db.get_or_404(Group, int(raw))


@bp.get('/statistics/export.xlsx')
@login_required
def export_statistics():
    from services.excel_export import build_workbook
    # Auth has already performed a read. Begin a fresh read-only snapshot so all
    # sheets agree even if an administrator records attendance during the export.
    db.session.rollback()
    db.session.connection(execution_options={'isolation_level':'REPEATABLE READ'})
    db.session.execute(db.text('SET TRANSACTION READ ONLY'))
    group = selected_group()
    period, start, end = filters()
    output = build_workbook(start, end, group)
    suffix = f'_group_{group.id}' if group else ''
    db.session.rollback()
    return send_file(output, mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        as_attachment=True, download_name=f'statistics{suffix}_{start}_{end}.xlsx')
