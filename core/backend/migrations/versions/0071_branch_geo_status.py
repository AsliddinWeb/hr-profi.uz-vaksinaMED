"""Filial joylashuvining ishonchliligi (manzildan avtomatik topilgan / tasdiqlangan / topilmagan)."""

import sqlalchemy as sa
from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("branches", sa.Column("geo_status", sa.String(10), nullable=True))
    # Avval qo'lda kiritilgan koordinatalar tasdiqlangan hisoblanadi
    op.execute("UPDATE branches SET geo_status = 'confirmed' WHERE latitude IS NOT NULL AND longitude IS NOT NULL")


def downgrade() -> None:
    op.drop_column("branches", "geo_status")
