"""Per-client biometric failure counter (E2-3).

Revision ID: 0003_client_failures
Revises: 0002_security
"""

from alembic import op
import sqlalchemy as sa

revision = "0003_client_failures"
down_revision = "0002_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "clients",
        sa.Column(
            "failed_verifications", sa.Integer(), nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "clients",
        sa.Column("last_failed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("clients", "last_failed_at")
    op.drop_column("clients", "failed_verifications")
