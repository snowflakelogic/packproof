"""Append-only artwork files with one sequence per product-linked artwork."""

import sqlalchemy as sa
from alembic import op

revision = "0003_artwork_versions"
down_revision = "0002_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "artworks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "product_id",
            sa.Integer(),
            sa.ForeignKey("packproof.products.id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema="packproof",
    )
    op.create_table(
        "artwork_versions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "artwork_id",
            sa.Uuid(),
            sa.ForeignKey("packproof.artworks.id"),
            nullable=False,
        ),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("original_filename", sa.String(255), nullable=False),
        sa.Column("object_path", sa.String(128), nullable=False, unique=True),
        sa.Column("mime_type", sa.String(32), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column(
            "uploader_id",
            sa.Uuid(),
            sa.ForeignKey("packproof.profiles.user_id"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "uploaded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            index=True,
        ),
        sa.Column("status", sa.String(32), nullable=False, server_default="uploaded"),
        sa.UniqueConstraint("artwork_id", "version_number", name="uq_artwork_version"),
        sa.CheckConstraint("version_number > 0", name="positive_version"),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 10485760", name="file_size"),
        sa.CheckConstraint(
            "width BETWEEN 1 AND 10000 AND height BETWEEN 1 AND 10000 "
            "AND width * height <= 25000000",
            name="image_dimensions",
        ),
        sa.CheckConstraint(
            "mime_type IN ('image/png','image/jpeg')", name="image_type"
        ),
        sa.CheckConstraint("length(sha256) = 64", name="hash_length"),
        sa.CheckConstraint("status = 'uploaded'", name="version_status"),
        schema="packproof",
    )
    roles = ["PUBLIC"]
    for role in ("anon", "authenticated", "service_role"):
        if op.get_bind().scalar(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :name"), {"name": role}
        ):
            roles.append(role)
    for table in ("artworks", "artwork_versions"):
        op.execute(f"ALTER TABLE packproof.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE packproof.{table} FROM {', '.join(roles)}")

    # Status may evolve in a later migration. Source evidence must stay intact.
    op.execute("""
        CREATE FUNCTION packproof.guard_version() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
          IF TG_OP = 'DELETE' OR
             (to_jsonb(OLD) - 'status') IS DISTINCT FROM (to_jsonb(NEW) - 'status')
          THEN
            RAISE EXCEPTION 'Version evidence is immutable';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER preserve_version BEFORE DELETE OR UPDATE
        ON packproof.artwork_versions
        FOR EACH ROW EXECUTE FUNCTION packproof.guard_version()
    """)


def downgrade() -> None:
    raise NotImplementedError("Use a reviewed forward migration to preserve data.")
