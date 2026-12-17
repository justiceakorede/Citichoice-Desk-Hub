"""persist rate limits and one-time TOTP use for emergency staff login

Revision ID: 0016
Revises: 0015
"""
import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "staff_login_attempts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("address_hash", sa.String(64), nullable=False),
        sa.Column("succeeded", sa.Boolean(), nullable=False),
        sa.Column("totp_counter", sa.Integer()),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("totp_counter", name="uq_staff_login_totp_counter"),
    )
    op.create_index("ix_staff_login_attempts_address_hash", "staff_login_attempts", ["address_hash"])
    op.create_index("ix_staff_login_attempts_occurred_at", "staff_login_attempts", ["occurred_at"])


def downgrade() -> None:
    op.drop_index("ix_staff_login_attempts_occurred_at", table_name="staff_login_attempts")
    op.drop_index("ix_staff_login_attempts_address_hash", table_name="staff_login_attempts")
    op.drop_table("staff_login_attempts")
