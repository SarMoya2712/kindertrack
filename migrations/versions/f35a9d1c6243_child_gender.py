"""Optional legacy gender; never infer or backfill demographic values."""
from alembic import op
import sqlalchemy as sa
revision = 'f35a9d1c6243'
down_revision = 'e24f8c0b5132'
branch_labels = None
depends_on = None


def upgrade():
    # Safe to repeat, including after an interrupted/manual application.
    op.execute('ALTER TABLE children ADD COLUMN IF NOT EXISTS gender VARCHAR(6)')
    op.execute("""DO $$ BEGIN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint
            WHERE conrelid = 'children'::regclass AND conname = 'ck_children_valid_gender') THEN
            ALTER TABLE children ADD CONSTRAINT ck_children_valid_gender
                CHECK (gender IS NULL OR gender IN ('male', 'female'));
        END IF;
    END $$""")


def downgrade():
    if op.get_bind().execute(sa.text('SELECT EXISTS (SELECT 1 FROM children WHERE gender IS NOT NULL)')).scalar():
        raise RuntimeError('Downgrade would discard recorded gender data.')
    op.execute('ALTER TABLE children DROP CONSTRAINT IF EXISTS ck_children_valid_gender')
    op.execute('ALTER TABLE children DROP COLUMN IF EXISTS gender')
