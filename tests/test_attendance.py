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


def test_status_corrections_billing_and_audit(authorized,app,clock):
    from services.statistics import statistics
    from services.groups import children_report, group_statistics
    from services.excel_export import build_workbook
    from openpyxl import load_workbook
    add_child(authorized,photos=[])
    assert authorized.get('/api/attendance?date=2026-10-14').json['rows'][0]['status']=='unmarked'
    response=post(authorized,clock,'absent')
    assert response.json['row']['status']=='absent' and response.json['row']['check_in'] is None
    assert response.json['counts']==dict(total_children=1,attended_today=0,absent=1)
    assert post(authorized,clock,'present',1).status_code==409
    assert post(authorized,clock,'correct',1,status='present',reason='').status_code==422
    assert post(authorized,clock,'correct',1,status='bad',reason='Причина').status_code==422
    for version,status,count in [(1,'present',1),(2,'absent',0),(3,'present',1)]:
        clock[0]+=timedelta(minutes=5)
        response=post(authorized,clock,'correct',version,status=status,reason='Исправление отметки')
        assert response.status_code==200
        assert response.json['counts']['attended_today']==count
        assert (response.json['row']['check_in'] is not None)==bool(count)
        with app.app_context():
            stats=statistics('2026-10-14','2026-10-14')
            assert stats['selected']['count']==count
            assert stats['selected']['amount']==Decimal('25000')*count
            assert children_report('2026-10-14','2026-10-14')[0][2]==count
            assert group_statistics('2026-10-14','2026-10-14')[0]['visits']==count
            with app.test_request_context():
                book=load_workbook(build_workbook('2026-10-14','2026-10-14'))
            assert len(list(book.worksheets[1].rows))==count+1
    assert post(authorized,clock,'correct',1,status='absent',reason='Устаревшее изменение').status_code==409
    with app.app_context():
        assert db.session.scalar(select(func.count(Attendance.id)))==1
        row=db.session.scalar(select(Attendance))
        assert row.arrival_at==clock[0].astimezone(timezone.utc)
        event=db.session.scalar(select(Audit).where(Audit.action=='attendance_corrected').order_by(Audit.id.desc()))
        assert event.old_value['status']=='absent' and event.new_value['status']=='present'
        assert event.admin_id==1 and event.created_at and event.details['reason']=='Исправление отметки'


def test_historical_times_preserved_and_past_correction(authorized,app,clock):
    add_child(authorized,photos=[])
    post(authorized,clock,'present')
    stamp=clock[0].astimezone(timezone.utc)
    with app.app_context():
        row=db.session.scalar(select(Attendance));row.check_in_at=stamp;row.check_out_at=stamp+timedelta(hours=1);db.session.commit()
    clock[0]+=timedelta(days=1)
    data=dict(csrf_token=csrf(authorized),date='2026-10-14',action='correct',version=1,status='absent',reason='Исправление')
    assert authorized.post('/api/attendance/1',data=data).status_code==200
    data.update(version=2,status='present')
    assert authorized.post('/api/attendance/1',data=data).status_code==200
    with app.app_context():
        row=db.session.scalar(select(Attendance))
        assert row.check_in_at==stamp and row.check_out_at==stamp+timedelta(hours=1)
    data.update(date='2026-10-16',version=0)
    assert authorized.post('/api/attendance/1',data=data).status_code==422


def test_tariff_snapshot_next_day_and_inactive(authorized,app,clock):
    add_child(authorized,photos=[])
    assert post(authorized,clock,'present').status_code==200
    with app.app_context():
        db.session.get(Child,1).attendance_price=Decimal('30000.50');db.session.commit()
    clock[0]+=timedelta(days=1)
    assert post(authorized,clock,'present').status_code==200
    with app.app_context():
        assert list(db.session.scalars(select(Attendance.amount).order_by(Attendance.id)))==[Decimal('25000'),Decimal('30000.50')]
        db.session.get(Child,1).status='inactive';db.session.commit()
    assert post(authorized,clock,'check_out',1).status_code==422
    clock[0]+=timedelta(days=1)
    assert post(authorized,clock,'present').status_code==409


def test_simultaneous_clicks_create_one_record_and_one_audit(authorized,app,clock):
    add_child(authorized,photos=[])
    def attempt(_):
        with app.app_context():
            try:return transition(1,clock[0].date(),'present',{'version':0})['row']['status']
            except AttendanceError:
                db.session.rollback();return 'conflict'
    with ThreadPoolExecutor(max_workers=4) as pool: results=list(pool.map(attempt,range(8)))
    assert results.count('present')==1 and results.count('conflict')==7
    with app.app_context():
        assert db.session.scalar(select(func.count(Attendance.id)))==1
        assert db.session.scalar(select(func.count(Audit.id)).where(Audit.action=='attendance_present'))==1
        db.session.add(Attendance(child_id=1,attendance_date=clock[0].date(),amount=0))
        with pytest.raises(IntegrityError):db.session.commit()
        db.session.rollback()


def test_audit_and_attendance_rollback_together(authorized,app,clock,monkeypatch):
    add_child(authorized,photos=[])
    def fail(*args,**kwargs):raise RuntimeError('test failure')
    monkeypatch.setattr('services.attendance.record',fail)
    assert post(authorized,clock,'present').status_code==500
    with app.app_context():assert db.session.scalar(select(func.count(Attendance.id)))==0


def test_journal_search_groups_localization_and_security(authorized,app,clock):
    add_child(authorized,photos=[])
    assert authorized.get('/api/attendance?q=Алиев&date=2026-10-14').json['rows'][0]['status']=='unmarked'
    assert authorized.get('/api/attendance?q=%25').json['rows']==[]
    assert authorized.get('/api/attendance?group_id=999').status_code==404
    assert authorized.get('/journal?date=bad').status_code==400
    assert authorized.post('/api/attendance/1',data={'action':'present'}).status_code==400
    client=app.test_client()
    assert client.get('/api/attendance').status_code==401
    assert client.get('/journal').status_code==302
    assert client.post('/api/attendance/1',data={'csrf_token':csrf(client)}).status_code==401
    for code,catalog in CATALOGS.items():
        authorized.post('/language/'+code,data={'csrf_token':csrf(authorized)})
        response=authorized.get('/journal?date=2026-10-14')
        assert response.status_code==200 and catalog['journal'] in response.text and catalog['unmarked'] in response.text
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
