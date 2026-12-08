"""Second-factor session flag and monotonic audit ordering.

Revision ID: 0002_security
Revises: 0001_initial
"""

from alembic import op
import sqlalchemy as sa

revision = "0002_security"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "auth_sessions",
        sa.Column(
            "totp_verified", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column(
        "audit_events", sa.Column("sequence", sa.Integer(), nullable=True)
    )
    # Backfill existing rows in their current insertion order.
    op.execute(
        "UPDATE audit_events SET sequence = sub.row_number FROM ("
        " SELECT id, ROW_NUMBER() OVER (ORDER BY created_at, id) AS row_number"
        " FROM audit_events) AS sub WHERE audit_events.id = sub.id"
    )
    op.create_index("ix_audit_events_sequence", "audit_events", ["sequence"])


def downgrade() -> None:
    op.drop_index("ix_audit_events_sequence", table_name="audit_events")
    op.drop_column("audit_events", "sequence")
    op.drop_column("auth_sessions", "totp_verified")
