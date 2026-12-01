"""Add manual attendance times, preserving all records and amounts."""
from alembic import op
import sqlalchemy as sa

revision = 'd13e7b9a4021'
down_revision = 'c32a91df087e'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('attendance', sa.Column('check_in_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('attendance', sa.Column('check_out_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('attendance', sa.Column('version', sa.Integer(), nullable=False, server_default='1'))
    # The recorded arrival is known; historical departures must not be invented.
    op.execute('UPDATE attendance SET check_in_at = created_at')
    op.create_check_constraint('ck_attendance_attendance_time_order', 'attendance',
        'check_out_at IS NULL OR (check_in_at IS NOT NULL AND check_out_at >= check_in_at)')


def downgrade():
    # Refuse a downgrade that would discard newly recorded arrivals/departures.
    connection = op.get_bind()
    if connection.execute(sa.text('SELECT EXISTS (SELECT 1 FROM attendance WHERE check_out_at IS NOT NULL OR version > 1 OR check_in_at IS DISTINCT FROM created_at)')).scalar():
        raise RuntimeError('Manual attendance data exists; downgrade would lose data.')
    op.drop_constraint('ck_attendance_attendance_time_order', 'attendance', type_='check')
    for column in ('version', 'check_out_at', 'check_in_at'):
        op.drop_column('attendance', column)
