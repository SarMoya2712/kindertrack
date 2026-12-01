"""Manual journal transitions, UTC times, audit, concurrency and report invariants."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo
import pytest
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError
from database import db
from database.models import Child, Attendance, Audit, Photo
from services.attendance import transition, AttendanceError
from services.localization import CATALOGS
from conftest import add_child, csrf, child_form

ZONE=ZoneInfo('Asia/Tashkent')


@pytest.fixture
def clock(monkeypatch):
    value=[datetime(2026,10,14,9,0,0,tzinfo=ZONE)]
    monkeypatch.setattr('services.attendance.now',lambda:value[0])
    monkeypatch.setattr('routes.journal.now',lambda:value[0])
    monkeypatch.setattr('routes.main.now',lambda:value[0])
    monkeypatch.setattr('services.statistics.now',lambda:value[0])
    return value


def post(client,clock,action,version=0,child_id=1,**values):
    return client.post(f'/api/attendance/{child_id}',data=dict(csrf_token=csrf(client),
        date=clock[0].date().isoformat(), action=action,version=version,**values))


def test_transitions_counts_duration_and_audit(authorized,app,clock):
    assert add_child(authorized,photos=[]).status_code==302
    assert post(authorized,clock,'check_out').status_code==409
    response=post(authorized,clock,'check_in')
    assert response.status_code==200
    assert response.json['row']['check_in']=='09:00:00'
    assert response.json['counts']==dict(total_children=1,attended_today=1,currently_present=1,not_arrived=0,checked_out=0)
    assert post(authorized,clock,'check_in').status_code==409
    clock[0]+=timedelta(hours=8,minutes=25)
    response=post(authorized,clock,'check_out',1)
    assert response.status_code==200
    assert response.json['row']['duration_seconds']==30300
    assert response.json['counts']==dict(total_children=1,attended_today=1,currently_present=0,not_arrived=0,checked_out=1)
    assert post(authorized,clock,'check_out',2).status_code==409
    assert post(authorized,clock,'check_in',2).status_code==409
    with app.app_context():
        row=db.session.scalar(select(Attendance))
        assert row.check_in_at.astimezone(timezone.utc).hour==4
        assert row.amount==Decimal('25000')
        assert db.session.scalar(select(func.count(Attendance.id)))==1
        events=db.session.scalars(select(Audit).where(Audit.entity_type=='attendance').order_by(Audit.id)).all()
        assert [a.action for a in events]==['attendance_check_in','attendance_check_out']
        assert events[1].old_value['check_out_at'] is None
        assert events[1].new_value['check_out_at'] is not None
    summary=authorized.get('/api/attendance/summary').json
    assert summary['attended_today']==1 and summary['checked_out']==1
    assert authorized.get('/statistics?period=today').status_code==200


def test_corrections_past_readonly_version_and_validation(authorized,app,clock):
    add_child(authorized,photos=[])
    post(authorized,clock,'check_in')
    clock[0]+=timedelta(days=1)
    past='2026-10-14'
    data=dict(csrf_token=csrf(authorized),date=past,action='check_out',version=1)
    assert authorized.post('/api/attendance/1',data=data).status_code==409
    data.update(action='correct',check_in=past+'T08:30',check_out=past+'T17:00',reason='Исправление времени')
    response=authorized.post('/api/attendance/1',data=data)
    assert response.status_code==200 and response.json['row']['duration_seconds']==30600
    assert authorized.post('/api/attendance/1',data=data).status_code==409
    data['version']=2
    for change in [dict(reason=''),dict(check_out=past+'T07:00'),dict(check_in='2026-10-13T08:00'),dict(check_in=past+'T08:00+05:00'),dict(date='2026-10-16')]:
        assert authorized.post('/api/attendance/1',data={**data,**change}).status_code==422
    with app.app_context():
        row=db.session.scalar(select(Attendance))
        assert row.amount==Decimal('25000') and row.version==2
        event=db.session.scalar(select(Audit).where(Audit.action=='attendance_corrected'))
        assert event.details['reason']=='Исправление времени'
    assert 'Исправление времени' in authorized.get('/audit?period=custom&start=2026-01-01&end=2026-12-31').text


def test_tariff_snapshot_next_day_and_inactive(authorized,app,clock):
    add_child(authorized,photos=[])
    assert post(authorized,clock,'check_in').status_code==200
    with app.app_context():
        db.session.get(Child,1).attendance_price=Decimal('30000.50');db.session.commit()
    clock[0]+=timedelta(days=1)
    assert post(authorized,clock,'check_in').status_code==200
    with app.app_context():
        assert list(db.session.scalars(select(Attendance.amount).order_by(Attendance.id)))==[Decimal('25000'),Decimal('30000.50')]
        db.session.get(Child,1).status='inactive';db.session.commit()
    # An inactive child already on site may still leave.
    assert post(authorized,clock,'check_out',1).status_code==200
    clock[0]+=timedelta(days=1)
    assert post(authorized,clock,'check_in').status_code==409


def test_simultaneous_clicks_create_one_record_and_one_audit(authorized,app,clock):
    add_child(authorized,photos=[])
    def attempt(_):
        with app.app_context():
            try:return transition(1,clock[0].date(),'check_in',{'version':0})['row']['status']
            except AttendanceError:
                db.session.rollback();return 'conflict'
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(attempt,range(8)))
    assert results.count('present')==1 and results.count('conflict')==7
    with app.app_context():
        assert db.session.scalar(select(func.count(Attendance.id)))==1
        assert db.session.scalar(select(func.count(Audit.id)).where(Audit.action=='attendance_check_in'))==1
        db.session.add(Attendance(child_id=1,attendance_date=clock[0].date(),amount=0))
        with pytest.raises(IntegrityError):db.session.commit()
        db.session.rollback()


def test_audit_and_attendance_rollback_together(authorized,app,clock,monkeypatch):
    add_child(authorized,photos=[])
    def fail(*args,**kwargs):raise RuntimeError('test failure')
    monkeypatch.setattr('services.attendance.record',fail)
    assert post(authorized,clock,'check_in').status_code==500
    with app.app_context():assert db.session.scalar(select(func.count(Attendance.id)))==0


def test_journal_search_groups_localization_and_security(authorized,app,clock):
    add_child(authorized,photos=[])
    assert authorized.get('/api/attendance?q=Алиев&date=2026-10-14').json['rows'][0]['status']=='not_arrived'
    assert authorized.get('/api/attendance?q=%25').json['rows']==[]
    assert authorized.get('/api/attendance?group_id=999').status_code==404
    assert authorized.get('/journal?date=bad').status_code==400
    assert authorized.post('/api/attendance/1',data={'action':'check_in'}).status_code==400
    client=app.test_client()
    assert client.get('/api/attendance').status_code==401
    assert client.get('/journal').status_code==302
    assert client.post('/api/attendance/1',data={'csrf_token':csrf(client)}).status_code==401
    for code,catalog in CATALOGS.items():
        authorized.post('/language/'+code,data={'csrf_token':csrf(authorized)})
        response=authorized.get('/journal?date=2026-10-14')
        assert response.status_code==200 and catalog['journal'] in response.text and catalog['not_arrived'] in response.text
    for path in ['/scanner','/unknown','/api/scan','/api/live/start','/api/live/frame']:
        assert authorized.get(path).status_code==404


def test_optional_photos_remove_last_and_upload_non_faces(authorized,app):
    assert add_child(authorized,photos=[]).status_code==302
    with app.app_context():assert db.session.scalar(select(func.count(Photo.id)))==0
    assert 'АА' in authorized.get('/children/1').text
    from conftest import image_bytes
    data=dict(child_form(),csrf_token=csrf(authorized),photos=[(image_bytes(),'plain.jpg')])
    assert authorized.post('/children/1/edit',data=data,content_type='multipart/form-data').status_code==302
    with app.app_context():
        photo=db.session.scalar(select(Photo)); photo_id=photo.id; path=app.config['DATA_DIR']/'photos'/photo.filename
        assert photo.embedding is None
    assert authorized.post('/children/1/edit',data=dict(child_form(),csrf_token=csrf(authorized),remove_photos=[str(photo_id)])).status_code==302
    assert not path.exists()
