"""Independent review state and append-only stage transitions."""

from alembic import op

revision = "0006_review_history"
down_revision = "0005_validation_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
    CREATE TABLE packproof.reviews (
      version_id uuid PRIMARY KEY REFERENCES packproof.artwork_versions,
      artwork_id uuid NOT NULL REFERENCES packproof.artworks,
      state varchar(24) NOT NULL,
      CONSTRAINT review_state CHECK (state IN ('design_lead','brand_manager',
        'regulatory','quality','print_vendor','ready','rejected','superseded'))
    )
    """)
    op.create_index(
        "ix_packproof_reviews_artwork_id", "reviews", ["artwork_id"], schema="packproof"
    )
    op.execute("""CREATE UNIQUE INDEX uq_ready_artwork ON packproof.reviews
      (artwork_id) WHERE state='ready'""")
    op.execute("""
    CREATE TABLE packproof.review_events (
      id uuid PRIMARY KEY,
      version_id uuid NOT NULL REFERENCES packproof.reviews,
      ordinal integer NOT NULL,
      prior varchar(24),
      resulting varchar(24) NOT NULL,
      action varchar(16) NOT NULL,
      actor_id uuid REFERENCES packproof.profiles,
      actor_name varchar(100),
      actor_role varchar(24),
      comment text NOT NULL,
      acknowledged boolean NOT NULL,
      report_id uuid REFERENCES packproof.validation_reports,
      occurred_at timestamptz NOT NULL,
      CONSTRAINT uq_event_order UNIQUE (version_id,ordinal),
      CONSTRAINT uq_stage_exit UNIQUE (version_id,prior),
      CONSTRAINT review_action CHECK (action IN
        ('initialized','submitted','approved','rejected','superseded')),
      CONSTRAINT reject_reason CHECK
        (action <> 'rejected' OR length(trim(comment)) > 0),
      CONSTRAINT event_actor CHECK (action='initialized' OR (actor_id IS NOT NULL
        AND actor_role IS NOT NULL AND actor_name IS NOT NULL)),
      CONSTRAINT approval_evidence CHECK
        (action <> 'approved' OR report_id IS NOT NULL)
    )
    """)
    for table in ("reviews", "review_events"):
        op.execute(f"ALTER TABLE packproof.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON packproof.{table} FROM PUBLIC")
        for role in ("anon", "authenticated", "service_role"):
            if (
                op.get_bind()
                .exec_driver_sql("SELECT 1 FROM pg_roles WHERE rolname=%s", (role,))
                .scalar()
            ):
                op.execute(f"REVOKE ALL ON packproof.{table} FROM {role}")
    op.execute("""
        CREATE FUNCTION packproof.guard_review_event() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog AS $$
        BEGIN
          RAISE EXCEPTION 'Review history is immutable';
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER preserve_review_event BEFORE UPDATE OR DELETE
        ON packproof.review_events FOR EACH ROW
        EXECUTE FUNCTION packproof.guard_review_event()
    """)
    op.execute("""
        INSERT INTO packproof.reviews(version_id,artwork_id,state)
        SELECT id, artwork_id, CASE WHEN version_number =
          max(version_number) OVER (PARTITION BY artwork_id)
          THEN 'design_lead' ELSE 'superseded' END
        FROM packproof.artwork_versions
    """)
    op.execute("""
        INSERT INTO packproof.review_events
          (id,version_id,ordinal,resulting,action,comment,acknowledged,occurred_at)
        SELECT gen_random_uuid(), version_id, 1, state, 'initialized',
            'Existing upload at workflow initialization', false, statement_timestamp()
        FROM packproof.reviews
    """)


def downgrade():
    raise NotImplementedError("Preserve review history with a forward migration.")
