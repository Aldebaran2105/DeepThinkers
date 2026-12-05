"""Store public SageMaker Processing snapshots and verified external branch links."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003_sagemaker_results"
down_revision = "0002_telemetry_delivery_meta"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sagemaker_demand_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("digest", sa.String(64), nullable=False, unique=True),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "sagemaker_demand_refresh_state",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("snapshot_id", sa.Uuid(), sa.ForeignKey("sagemaker_demand_snapshots.id")),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True)),
        sa.Column("last_success_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.String(48)),
        sa.Column("verification", sa.String(16)),
        sa.CheckConstraint("id = 1", name="ck_sagemaker_refresh_singleton"),
    )
    op.create_table(
        "sagemaker_branch_mapping",
        sa.Column("external_id", sa.String(32), primary_key=True),
        sa.Column("branch_id", sa.Uuid(), sa.ForeignKey("branches.id", ondelete="CASCADE"), nullable=False, unique=True),
    )


def downgrade():
    op.drop_table("sagemaker_branch_mapping")
    op.drop_table("sagemaker_demand_refresh_state")
    op.drop_table("sagemaker_demand_snapshots")
