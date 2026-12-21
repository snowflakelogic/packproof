"""Append-only rule results scoped to immutable extraction evidence."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005_validation_reports"
down_revision = "0004_extraction_runs"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "validation_reports",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id",
            sa.Uuid(),
            sa.ForeignKey("packproof.extraction_runs.id"),
            nullable=False,
        ),
        sa.Column(
            "checked_by",
            sa.Uuid(),
            sa.ForeignKey("packproof.profiles.user_id"),
            nullable=False,
        ),
        sa.Column("engine", sa.String(48), nullable=False),
        sa.Column("catalog_sha256", sa.String(64), nullable=False),
        sa.Column("report", JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint(
            "run_id", "engine", "catalog_sha256", name="uq_check_inputs"
        ),
        sa.CheckConstraint("length(catalog_sha256)=64", name="catalog_digest"),
        schema="packproof",
    )
    op.execute("ALTER TABLE packproof.validation_reports ENABLE ROW LEVEL SECURITY")
    for role in ("PUBLIC", "anon", "authenticated", "service_role"):
        if role == "PUBLIC" or op.get_bind().scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname=:role"), {"role": role}
        ):
            op.execute(f"REVOKE ALL ON packproof.validation_reports FROM {role}")
    op.execute("""
        CREATE FUNCTION packproof.guard_report() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
          RAISE EXCEPTION 'Validation history is immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER preserve_report BEFORE UPDATE OR DELETE
        ON packproof.validation_reports
        FOR EACH ROW EXECUTE FUNCTION packproof.guard_report()
    """)


def downgrade():
    raise NotImplementedError("Use a reviewed forward migration to preserve evidence.")
