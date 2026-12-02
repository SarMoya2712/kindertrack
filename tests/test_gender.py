"""Explicit demographic input, legacy preservation and live roster counts."""
from importlib import import_module
from decimal import Decimal
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from flask_migrate import downgrade, upgrade
from alembic.migration import MigrationContext
from alembic.operations import Operations
from database import db
from database.models import Child, Audit
from services.demographics import gender_counts
from services.groups import group_statistics
from conftest import add_child, child_form, csrf


def test_gender_required_validated_and_editable(authorized, app):
    for value in ['', 'unknown', 'MALE']:
        assert add_child(authorized, photos=[], overrides={'gender':value}).status_code == 200
    data=child_form();data.pop('gender');data['csrf_token']=csrf(authorized)
    assert authorized.post('/children/new',data=data).status_code == 200
    with app.app_context(): assert db.session.scalar(select(Child)) is None
    assert add_child(authorized,photos=[]).status_code == 302
    assert authorized.post('/children/1/edit',data=dict(child_form(),gender='female',csrf_token=csrf(authorized))).status_code == 302
    with app.app_context():
        child=db.session.get(Child,1)
        assert child.gender=='female' and child.attendance_price==Decimal('25000')
        event=db.session.scalar(select(Audit).where(Audit.action=='child_edited'))
        assert event.old_value['gender']=='male' and event.new_value['gender']=='female'
        child.gender='other'
        with pytest.raises(IntegrityError): db.session.commit()
        db.session.rollback()
    assert 'data-child-gender' in authorized.get('/children/1').text


def test_legacy_unspecified_filters_and_counts(authorized,app):
    for gender in ['male','female','male']:
        add_child(authorized,photos=[],overrides={'gender':gender})
    with app.app_context():
        db.session.get(Child,3).gender=None;db.session.commit()
        assert gender_counts()==dict(male=1,female=1,unspecified=1)
        assert group_statistics('2026-01-01','2026-12-31')[0]['gender_counts']==gender_counts()
        assert gender_counts(999)==dict(male=0,female=0,unspecified=0)
    for gender,child_id in [('male',1),('female',2),('unspecified',3)]:
        html=authorized.get('/children?gender='+gender).text
        assert f'/children/{child_id}"' in html
        for other in {1,2,3}-{child_id}: assert f'/children/{other}"' not in html
        assert f'name="gender" value="{gender}"' in html
    assert authorized.get('/api/attendance/summary').json['gender_counts']==dict(male=1,female=1,unspecified=1)
    assert authorized.post('/children/3/edit',data=dict(child_form(),gender='',csrf_token=csrf(authorized))).status_code==302
    with app.app_context(): assert db.session.get(Child,3).gender is None
    assert authorized.post('/children/3/edit',data=dict(child_form(),gender='female',csrf_token=csrf(authorized))).status_code==302
    assert authorized.get('/api/attendance/summary').json['gender_counts']==dict(male=1,female=2,unspecified=0)
    for path in ['/','/groups','/groups/1']:
        assert 'data-gender-distribution' in authorized.get(path).text


def test_gender_migration_preserves_legacy_and_is_repeatable(app):
    with app.app_context():
        downgrade(revision='e24f8c0b5132')
        db.session.execute(text("INSERT INTO children(first_name,last_name,group_id,registration_date,attendance_price,status,created_at) VALUES ('Азиз','Алиев',1,'2026-01-01',25000,'active',CURRENT_TIMESTAMP)"))
        db.session.commit()
        upgrade()
        child=db.session.scalar(select(Child))
        assert child.gender is None and child.first_name=='Азиз'
        child.gender='female';db.session.commit()
        migration=import_module('migrations.versions.f35a9d1c6243_child_gender')
        connection=db.session.connection()
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            migration.upgrade()
        db.session.commit();db.session.expire_all()
        assert db.session.scalar(select(Child.gender))=='female'
