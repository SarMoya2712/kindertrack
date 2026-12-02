"""Current roster counts, independent of attendance and billing."""
from sqlalchemy import select, func
from database import db
from database.models import Child


def gender_counts(group_id=None):
    query = select(
        func.count(Child.id).filter(Child.gender == 'male'),
        func.count(Child.id).filter(Child.gender == 'female'),
        func.count(Child.id).filter(Child.gender.is_(None)))
    if group_id is not None:
        query = query.where(Child.group_id == group_id)
    male, female, unspecified = db.session.execute(query).one()
    return dict(male=male, female=female, unspecified=unspecified)
