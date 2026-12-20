"""Create the private product catalogue."""

import sqlalchemy as sa
from alembic import op

revision = "0001_product_master"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_code", sa.String(64), nullable=False, unique=True),
        sa.Column("product_name", sa.String(), nullable=False),
        sa.Column("variant", sa.String(), nullable=False),
        sa.Column("net_quantity_value", sa.Numeric(12, 3), nullable=False),
        sa.Column("net_quantity_unit", sa.String(2), nullable=False),
        sa.Column("mrp_inr", sa.Numeric(12, 2), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("length(trim(product_code)) > 0", name="code_required"),
        sa.CheckConstraint("length(trim(product_name)) > 0", name="name_required"),
        sa.CheckConstraint("length(trim(variant)) > 0", name="variant_required"),
        sa.CheckConstraint("net_quantity_value > 0", name="positive_quantity"),
        sa.CheckConstraint(
            "net_quantity_unit IN ('ml','l','g','kg')", name="valid_unit"
        ),
        sa.CheckConstraint("mrp_inr > 0", name="positive_mrp"),
        schema="packproof",
    )
    op.create_table(
        "product_ingredients",
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("packproof.products.id"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.CheckConstraint("position > 0", name="positive_ingredient_position"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ingredient_required"),
        schema="packproof",
    )
    op.create_table(
        "approved_claims",
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("packproof.products.id"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column("claim", sa.String(), nullable=False),
        sa.CheckConstraint("position > 0", name="positive_claim_position"),
        sa.CheckConstraint("length(trim(claim)) > 0", name="claim_required"),
        sa.UniqueConstraint("product_id", "claim"),
        schema="packproof",
    )

    # Plain PostgreSQL test instances may lack Supabase's client roles.
    roles = {"PUBLIC"}
    for role in ("anon", "authenticated", "service_role"):
        if op.get_bind().scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
        ):
            roles.add(role)
    grantees = ", ".join(sorted(roles))
    op.execute(f"REVOKE ALL ON SCHEMA packproof FROM {grantees}")
    for table in (
        "products",
        "product_ingredients",
        "approved_claims",
        "alembic_version",
    ):
        op.execute(f"ALTER TABLE packproof.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE packproof.{table} FROM {grantees}")
    op.execute(f"REVOKE ALL ON SEQUENCE packproof.products_id_seq FROM {grantees}")


def downgrade() -> None:
    raise NotImplementedError("Use a reviewed forward migration to preserve data.")
