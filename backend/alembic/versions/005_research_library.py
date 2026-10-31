"""Persistent research references and controlled sharing."""

from alembic import op
import sqlalchemy as sa

revision = "005_research_library"
down_revision = "004_registration_approval"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "research_references",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column(
            "owner_id",
            sa.String(64),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("author", sa.String(120), nullable=False),
        sa.Column("category", sa.String(80), nullable=False),
        sa.Column("tags", sa.Text(), nullable=False),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("stored_name", sa.String(100), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column(
            "visibility", sa.String(12),
            nullable=False, server_default="private",
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True),
            nullable=False, server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "visibility IN ('private','shared')",
            name="ck_research_visibility",
        ),
    )

    op.create_index(
        "ix_research_owner", "research_references", ["owner_id"]
    )


def downgrade():
    op.drop_index(
        "ix_research_owner", table_name="research_references"
    )
    op.drop_table("research_references")
