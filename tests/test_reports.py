"""Real PostgreSQL report totals, local-date filters, localization and private media."""
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo
from flask import template_rendered
import pytest
from database import db
from database.models import Child, Attendance, UnknownFace, Scan
from services.localization import CATALOGS
from conftest import csrf, image_bytes

DAY=date(2026,10,13)
ZONE=ZoneInfo('Asia/Tashkent')
ATTENDANCES=[(1,'2026-10-13','10.10'),(2,'2026-10-13','20.20'),(1,'2026-10-12','10.10'),
             (3,'2026-10-07','5.00'),(3,'2026-09-30','100.00'),(3,'2026-01-01','1.00')]


@pytest.fixture
def report_data(app, monkeypatch):
    monkeypatch.setattr('services.statistics.now', lambda:datetime(2026,10,13,12,tzinfo=ZONE))
    with app.app_context():
        for i in range(1,4):
            db.session.add(Child(group_id=1, id=i,first_name=f'Ребёнок {i}',last_name='Тест',registration_date=date(2026,1,1),
                attendance_price=Decimal('999999.99'),status='inactive' if i==3 else 'active'))
        db.session.flush()
        for child,day,amount in ATTENDANCES:
            db.session.add(Attendance(child_id=child,attendance_date=date.fromisoformat(day),amount=Decimal(amount)))
        for i,stamp in enumerate(['2026-10-12T23:59:59','2026-10-13T00:00:00','2026-10-13T23:59:59',
                                   '2026-10-14T00:00:00','2026-10-07T00:00:00','2026-09-30T12:00:00'],1):
            name=f'unknown-{i}.jpg';(app.config['DATA_DIR']/'photos'/name).write_bytes(image_bytes().getvalue())
            db.session.add(UnknownFace(filename=name,created_at=datetime.fromisoformat(stamp).replace(tzinfo=ZONE),
                confidence=None if i==1 else .25, reason='low_confidence' if i==2 else 'not_found'))
        for i,child,status in [(8,1,'success'),(9,1,'already'),(10,2,'recognized')]:
            db.session.add(Scan(child_id=child,status=status,created_at=datetime(2026,10,13,i,tzinfo=ZONE)))
        db.session.add(Scan(status='low_confidence',created_at=datetime(2026,10,13,11,tzinfo=ZONE)))
        db.session.commit()
    return ATTENDANCES


@contextmanager
def contexts(app):
    captured=[]
    def receive(sender, template, context, **extra): captured.append(context)
    template_rendered.connect(receive,app)
    try: yield captured
    finally: template_rendered.disconnect(receive,app)




@pytest.mark.parametrize('period,start,end',[
 ('today','2026-10-13','2026-10-13'),('yesterday','2026-10-12','2026-10-12'),
 ('7days','2026-10-07','2026-10-13'),('30days','2026-09-14','2026-10-13'),
 ('month','2026-10-01','2026-10-13'),('previous_month','2026-09-01','2026-09-30'),
 ('year','2026-01-01','2026-10-13'),('custom','2026-09-30','2026-10-12')])
def test_every_statistics_filter(authorized, app, report_data, period,start,end):
    selected=[(child,Decimal(amount)) for child,day,amount in ATTENDANCES if start<=day<=end]
    for path in ['/','/statistics']:
        with contexts(app) as rendered:
            response=authorized.get(path,query_string={'period':period,'start':start,'end':end})
        assert response.status_code==200
        data=rendered[-1];stats=data['stats']
        assert (data['start'],data['end'])==(start,end)
        assert stats['selected']['count']==len(selected)
        assert stats['selected']['unique']==len({child for child,_ in selected})
        assert stats['selected']['amount']==sum((amount for _,amount in selected),Decimal(0))
        days=(date.fromisoformat(end)-date.fromisoformat(start)).days+1
        assert len(stats['chart'])==days
        assert stats['average']==(Decimal(len(selected))/days).quantize(Decimal('.01'))
        assert sum(row['count'] for row in stats['chart'])==len(selected)
        assert sum(Decimal(row['amount']) for row in stats['chart'])==stats['selected']['amount']
        assert stats['chart'][0]['day']==start and stats['chart'][-1]['day']==end






@pytest.mark.parametrize('query', [
 'period=custom&start=bad&end=2026-10-13', 'period=custom&start=2026-10-14&end=2026-10-13',
 'period=custom&start=2020-01-01&end=2026-10-13', 'period=custom',
 'period=custom&start=9999-12-31&end=9999-12-31'])
def test_invalid_ranges_show_error_and_safe_default(authorized, app, query):
    for path in ['/','/statistics']:
        response=authorized.get(path+'?'+query)
        assert response.status_code==200 and CATALOGS['ru']['date_invalid'] in response.text


def test_empty_period_zeros_and_three_languages(authorized, app, report_data):
    for language in CATALOGS:
        authorized.post('/language/'+language,data={'csrf_token':csrf(authorized)})
        for path in ['/','/statistics']:
            with contexts(app) as rendered:
                response=authorized.get(path+'?period=custom&start=2025-12-01&end=2025-12-03')
            assert response.status_code==200
            if path!='/unknown':
                stats=rendered[-1]['stats']
                assert stats['selected']['count']==0 and stats['selected']['amount']==0
                assert stats['selected']['unique']==0 and stats['average']==0
                assert all(row['count']==0 and Decimal(row['amount'])==0 for row in stats['chart'])
                assert CATALOGS[language]['journal' if path=='/' else 'no_period_attendance'] in response.text
            else: assert CATALOGS[language]['no_unknown_period'] in response.text
            assert '/language/en' not in response.text
    assert all(set(catalog)==set(CATALOGS['ru']) for catalog in CATALOGS.values())
