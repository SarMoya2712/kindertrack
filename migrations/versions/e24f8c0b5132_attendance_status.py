"""Explicit absence; preserve historical arrival, departure and tariff snapshots."""
from alembic import op
import sqlalchemy as sa
revision = 'e24f8c0b5132'
down_revision = 'd13e7b9a4021'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('attendance', sa.Column('status', sa.String(8), nullable=False, server_default='present'))
    op.add_column('attendance', sa.Column('arrival_at', sa.DateTime(timezone=True), nullable=True))
    op.execute('UPDATE attendance SET arrival_at = COALESCE(check_in_at, created_at)')
    op.create_check_constraint('ck_attendance_attendance_status', 'attendance', "status IN ('present', 'absent')")


def downgrade():
    if op.get_bind().execute(sa.text("SELECT EXISTS (SELECT 1 FROM attendance WHERE status = 'absent' OR arrival_at IS DISTINCT FROM COALESCE(check_in_at, created_at))")).scalar():
        raise RuntimeError('Downgrade would discard explicit absence and correction data.')
    op.drop_constraint('ck_attendance_attendance_status', 'attendance', type_='check')
    op.drop_column('attendance', 'arrival_at')
    op.drop_column('attendance', 'status')
