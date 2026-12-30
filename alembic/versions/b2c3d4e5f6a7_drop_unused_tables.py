"""Drop 14 unused/empty tables to simplify schema.

Revision ID: b2c3d4e5f6a7
Revises: a1b2c3d4e5f6
Create Date: 2026-12-22 11:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2c3d4e5f6a7"
down_revision: Union[str, Sequence[str], None] = "a1b2c3d4e5f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Ordered children-first for foreign keys (webhook_deliveries -> webhook_endpoints).
_UNUSED_TABLES = [
    "webhook_deliveries",
    "webhook_endpoints",
    "incident_updates",
    "abuse_flags",
    "announcements",
    "cohorts",
    "connectors",
    "nps_responses",
    "platform_admin_keys",
    "platform_logs",
    "product_events",
    "provider_invoices",
    "security_findings",
    "service_traces",
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    for table_name in _UNUSED_TABLES:
        if inspector.has_table(table_name):
            op.drop_table(table_name)


def downgrade() -> None:
    # Intentionally omitted: removed dead tables carried no runtime writers or data.
    pass
