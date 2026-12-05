"""Hudud nazorati: smena davomida hududdan chiqish/qaytish va tashqarida o'tgan vaqt."""

import sqlalchemy as sa
from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attendance_records", sa.Column("zone_inside", sa.Boolean(), nullable=True))
    op.add_column("attendance_records", sa.Column("zone_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("attendance_records", sa.Column("zone_distance_m", sa.Integer(), nullable=True))
    op.add_column("attendance_records", sa.Column("zone_exit_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("attendance_records", sa.Column("zone_out_minutes", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("attendance_records", sa.Column("zone_alerted", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "attendance_zone_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("record_id", sa.BigInteger(), sa.ForeignKey("attendance_records.id", ondelete="CASCADE"), nullable=False),
        sa.Column("employee_id", sa.Integer(), sa.ForeignKey("employees.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("distance_m", sa.Integer(), nullable=True),
        sa.Column("lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("lng", sa.Numeric(9, 6), nullable=True),
    )
    op.create_index("ix_attendance_zone_events_record_id", "attendance_zone_events", ["record_id"])
    op.create_index("ix_attendance_zone_events_employee_id", "attendance_zone_events", ["employee_id"])


def downgrade() -> None:
    op.drop_table("attendance_zone_events")
    for c in ("zone_alerted", "zone_out_minutes", "zone_exit_at", "zone_distance_m", "zone_seen_at", "zone_inside"):
        op.drop_column("attendance_records", c)
