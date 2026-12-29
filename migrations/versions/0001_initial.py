"""Create current order state and event history.

Revision ID: 0001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "order_state",
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("order_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("event_ts", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('PLACED', 'SHIPPED', 'DELIVERED', 'CANCELLED')", name="ck_order_state_status"),
        sa.PrimaryKeyConstraint("tenant_id", "order_id"),
    )
    op.create_index("ix_order_state_tenant_active", "order_state", ["tenant_id", "status", "order_id"])
    op.create_table(
        "order_events",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=100), nullable=False),
        sa.Column("order_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("event_ts", sa.BigInteger(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "order_id", "event_ts", "status", name="uq_order_event_identity"),
    )
    op.create_index("ix_order_events_tenant_order_ts", "order_events", ["tenant_id", "order_id", "event_ts", "id"])


def downgrade() -> None:
    op.drop_index("ix_order_events_tenant_order_ts", table_name="order_events")
    op.drop_table("order_events")
    op.drop_index("ix_order_state_tenant_active", table_name="order_state")
    op.drop_table("order_state")
