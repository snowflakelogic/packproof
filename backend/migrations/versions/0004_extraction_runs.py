"""Private extraction history, one active request per immutable version."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004_extraction_runs"
down_revision = "0003_artwork_versions"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "extraction_runs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("packproof.artwork_versions.id"),
            nullable=False,
        ),
        sa.Column(
            "requested_by",
            sa.Uuid(),
            sa.ForeignKey("packproof.profiles.user_id"),
            nullable=False,
        ),
        sa.Column("image_hash", sa.String(64), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("pipeline", sa.String(48), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("duration_ms", sa.Integer()),
        sa.Column("error", sa.String(48)),
        sa.Column("result", JSONB()),
        sa.CheckConstraint(
            "status IN ('running','success','partial','failed')", name="run_state"
        ),
        sa.CheckConstraint("length(image_hash)=64", name="run_digest"),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms>=0", name="elapsed"),
        sa.CheckConstraint(
            "(status='running' AND finished_at IS NULL) OR "
            "(status<>'running' AND finished_at IS NOT NULL)",
            name="run_finished",
        ),
        schema="packproof",
    )
    op.create_index(
        "ix_run_history",
        "extraction_runs",
        ["version_id", "started_at"],
        schema="packproof",
    )
    op.create_index(
        "uq_active_extraction",
        "extraction_runs",
        ["version_id"],
        schema="packproof",
        unique=True,
        postgresql_where=sa.text("status='running'"),
    )
    op.create_index(
        "uq_success_extraction",
        "extraction_runs",
        ["version_id", "image_hash", "pipeline", "model"],
        schema="packproof",
        unique=True,
        postgresql_where=sa.text("status='success'"),
    )
    op.execute("ALTER TABLE packproof.extraction_runs ENABLE ROW LEVEL SECURITY")
    for role in ("PUBLIC", "anon", "authenticated", "service_role"):
        if role == "PUBLIC" or op.get_bind().scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname=:role"), {"role": role}
        ):
            op.execute(f"REVOKE ALL ON packproof.extraction_runs FROM {role}")
    op.execute("""
        CREATE FUNCTION packproof.guard_run() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR OLD.status <> 'running' THEN
            RAISE EXCEPTION 'Finished extraction evidence is immutable';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER preserve_run BEFORE UPDATE OR DELETE ON packproof.extraction_runs
        FOR EACH ROW EXECUTE FUNCTION packproof.guard_run()
    """)


def downgrade():
    raise NotImplementedError("Use a reviewed forward migration to preserve evidence.")
