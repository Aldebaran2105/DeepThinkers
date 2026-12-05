"""Idempotent edge event metadata and replay diagnostics."""
from alembic import op

revision = "0002_telemetry_delivery_meta"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    # 0001 initially used metadata.create_all; tolerate that schema and installations
    # which applied the older revision before these fields were added to the model.
    for name, sql_type in (
        ("source_event_id", "UUID"),
        ("interval_seconds", "DOUBLE PRECISION"),
        ("processing_latency_ms", "DOUBLE PRECISION"),
        ("frames_processed", "INTEGER"),
        ("frames_discarded", "INTEGER"),
        ("source_mode", "VARCHAR(30)"),
        ("model_version", "VARCHAR(100)"),
    ):
        op.execute(f"ALTER TABLE telemetry_events ADD COLUMN IF NOT EXISTS {name} {sql_type}")
    op.execute("CREATE UNIQUE INDEX IF NOT EXISTS ix_telemetry_events_source_event_id "
               "ON telemetry_events (source_event_id)")


def downgrade():
    op.execute("DROP INDEX IF EXISTS ix_telemetry_events_source_event_id")
    for name in ("model_version", "source_mode", "frames_discarded", "frames_processed",
                 "processing_latency_ms", "interval_seconds", "source_event_id"):
        op.execute(f"ALTER TABLE telemetry_events DROP COLUMN IF EXISTS {name}")
