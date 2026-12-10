"""Single-use supervisor approvals, audit sequence and balance check (E3-6, E2-13, E2-14).

Revision ID: 0006_approval_and_model_fixes
Revises: 0005_persistent_state
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_approval_and_model_fixes"
down_revision = "0005_persistent_state"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # E3-6: one row per approval token actually used. A second presentation of
    # the same jti is refused by the primary key.
    op.create_table(
        "used_approvals",
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("jti"),
    )
    op.create_index("ix_used_approvals_expires_at", "used_approvals", ["expires_at"])

    # E2-13: the model declares ``sequence`` NOT NULL; the initial migration
    # created it nullable, which made ``alembic check`` fail.
    op.execute("UPDATE audit_events SET sequence = 0 WHERE sequence IS NULL")
    with op.batch_alter_table("audit_events") as batch:
        batch.alter_column(
            "sequence", existing_type=sa.Integer(), nullable=False,
            server_default=sa.text("0"),
        )

    # E2-14: the service refuses a negative balance; the database enforces it too.
    with op.batch_alter_table("accounts") as batch:
        batch.create_check_constraint(
            "ck_accounts_balance_non_negative", "balance >= 0",
        )


def downgrade() -> None:
    with op.batch_alter_table("accounts") as batch:
        batch.drop_constraint("ck_accounts_balance_non_negative", type_="check")
    with op.batch_alter_table("audit_events") as batch:
        batch.alter_column(
            "sequence", existing_type=sa.Integer(), nullable=True,
            server_default=None,
        )
    op.drop_index("ix_used_approvals_expires_at", table_name="used_approvals")
    op.drop_table("used_approvals")
