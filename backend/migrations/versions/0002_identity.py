"""Add private profiles and a single trusted role per Auth subject."""

import sqlalchemy as sa
from alembic import op

revision = "0002_identity"
down_revision = "0001_product_master"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "profiles",
        sa.Column("user_id", sa.Uuid(), primary_key=True),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema="packproof",
    )
    op.create_table(
        "user_roles",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("packproof.profiles.user_id"),
            primary_key=True,
        ),
        sa.Column(
            "role",
            sa.Enum(
                "designer",
                "design_lead",
                "brand_manager",
                "regulatory",
                "quality",
                "print_vendor",
                name="valid_role",
                native_enum=False,
                create_constraint=True,
            ),
            nullable=False,
        ),
        schema="packproof",
    )
    roles = ["PUBLIC"]
    for name in ("anon", "authenticated", "service_role"):
        if op.get_bind().scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": name}
        ):
            roles.append(name)
    for table in ("profiles", "user_roles"):
        op.execute(f"ALTER TABLE packproof.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE packproof.{table} FROM {', '.join(roles)}")


def downgrade() -> None:
    raise NotImplementedError("Use a reviewed forward migration to preserve data.")
