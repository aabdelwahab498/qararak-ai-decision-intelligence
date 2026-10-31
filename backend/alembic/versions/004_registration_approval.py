"""Add registration approval state while preserving existing accounts."""

from alembic import op
import sqlalchemy as sa

revision = "004_registration_approval"
down_revision = "003_expand_operation_id"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users",
        sa.Column(
            "registration_status",
            sa.String(length=16),
            nullable=False,
            server_default="approved",
        ),
    )

    op.create_check_constraint(
        "ck_users_registration_status",
        "users",
        "registration_status IN ('pending', 'approved', 'rejected')",
    )


def downgrade():
    op.drop_constraint(
        "ck_users_registration_status",
        "users",
        type_="check",
    )
    op.drop_column("users", "registration_status")
