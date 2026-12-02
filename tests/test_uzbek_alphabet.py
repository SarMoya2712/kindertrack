"""Reformed UI alphabet without transliterating keys or personal data."""
from io import BytesIO
import json
from pathlib import Path
import re
import unicodedata
from openpyxl import load_workbook
from sqlalchemy import select
from database import db
from database.models import Child
from services.localization import CATALOGS
from conftest import add_child, child_form, csrf


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)


def test_catalog_uses_reformed_letters_and_preserves_keys():
    path=Path(__file__).resolve().parents[1]/'translations/uz_lat.json'
    catalog=json.loads(path.read_bytes().decode('utf-8', errors='strict'))
    assert set(catalog)==set(CATALOGS['ru'])==set(CATALOGS['uz_cyr'])
    obsolete=re.compile(r"[og][ʻʼ‘’'`´‛′ʹ]|sh|ch",re.IGNORECASE)
    for value in strings(catalog):
        assert not obsolete.search(value),value
        assert unicodedata.is_normalized('NFC',value)
        assert '\ufffd' not in value
    assert catalog['logout']=='Çiqiş'
    assert catalog['full_name']=='F.I.Ş.'
    assert catalog['previous_month']=='Ötgan oy'
    assert catalog['gender_male']=='Öğil bola'
    assert catalog['overview']=='Har kuni eʼtibor va ğamxörlik bilan'
    assert catalog['export_children']=='Bolalar böyiça'
    assert 'check_in_at' in catalog  # keys remain stable


def test_localized_pages_validation_and_excel_preserve_names(authorized,app):
    name=dict(first_name='Shahlo',last_name='Oʻgʻil',middle_name='Chori')
    assert add_child(authorized,photos=[],overrides=name).status_code==302
    authorized.post('/language/uz_lat',data={'csrf_token':csrf(authorized)})
    catalog=CATALOGS['uz_lat']
    for path,key in [('/children/1','gender_male'),('/children/1/edit','edit_child'),
                     ('/journal','check_in'),('/statistics','download_excel'),('/audit','audit')]:
        response=authorized.get(path)
        assert response.status_code==200 and catalog[key] in response.data.decode('utf-8')
    assert 'Oʻgʻil Shahlo Chori' in authorized.get('/children/1').text
    invalid=authorized.post('/children/new',data=dict(child_form(),gender='',csrf_token=csrf(authorized)))
    assert invalid.status_code==200 and catalog['invalid_form'] in invalid.text
    # An arrival ensures the existing personal data is also exercised in Excel.
    day=authorized.get('/api/attendance').json['rows'][0]
    from services.audit import now
    with app.app_context(): today=now().date().isoformat()
    assert authorized.post('/api/attendance/1',data=dict(csrf_token=csrf(authorized),date=today,action='present',version=day['version'])).status_code==200
    response=authorized.get('/statistics/export.xlsx?period=today')
    assert response.status_code==200
    workbook=load_workbook(BytesIO(response.data))
    assert workbook.sheetnames==[catalog[key] for key in ['export_summary','export_attendance','export_children','export_groups']]
    values=[cell.value for sheet in workbook for row in sheet for cell in row]
    assert 'F.I.Ş.' in values and 'Oʻgʻil Shahlo Chori' in values
    assert catalog['historical_tariff'] in values
    with app.app_context():
        child=db.session.scalar(select(Child))
        assert {key:getattr(child,key) for key in name}==name
