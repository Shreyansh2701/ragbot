"""Add Super Admin schema, security lockout/suspend columns, and remove legacy plan/billing columns.

Revision ID: a1b2c3d4e5f6
Revises: 61f600d07e11
Create Date: 2026-12-22 10:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "61f600d07e11"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Legacy customer plan/billing columns to drop if present on pre-existing DBs.
_LEGACY_PLAN_BILLING_COLUMNS = {
    "plan",
    "plan_id",
    "plan_name",
    "plan_tier",
    "billing_email",
    "billing_status",
    "billing_cycle",
    "billing_address",
    "subscription_id",
    "subscription_status",
    "stripe_customer_id",
    "stripe_subscription_id",
    "mrr_cents",
    "arr_cents",
}


def _add_column_if_missing(inspector: sa.Inspector, table_name: str, column: sa.Column) -> None:
    if not inspector.has_table(table_name):
        return
    cols = {c["name"] for c in inspector.get_columns(table_name)}
    if column.name not in cols:
        with op.batch_alter_table(table_name) as batch_op:
            batch_op.add_column(column)


def upgrade() -> None:
    """Create missing customer & Super Admin tables and apply security hardening columns."""
    import app.db.models  # noqa: F401
    import admin.backend.models  # noqa: F401
    from app.db.session import Base as AppBase
    from admin.backend.database import AdminBase

    bind = op.get_bind()
    inspector = sa.inspect(bind)

    # 1. Ensure newer customer tables exist
    for table in AppBase.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            table.create(bind=bind, checkfirst=True)

    # 2. Ensure columns added to customer tables after revision 61f600d07e11 exist
    inspector = sa.inspect(bind)
    _add_column_if_missing(inspector, "users", sa.Column("workspace_name", sa.String(120), nullable=True))
    _add_column_if_missing(inspector, "users", sa.Column("workspace_owner_id", sa.String(36), nullable=True))
    _add_column_if_missing(
        inspector,
        "users",
        sa.Column("role", sa.String(30), nullable=False, server_default="owner"),
    )
    _add_column_if_missing(inspector, "users", sa.Column("onboarding_progress", sa.Text(), nullable=True))

    _add_column_if_missing(
        inspector,
        "knowledge_bases",
        sa.Column("environment", sa.String(10), nullable=False, server_default="test"),
    )
    _add_column_if_missing(inspector, "knowledge_bases", sa.Column("pipeline_settings", sa.Text(), nullable=True))
    _add_column_if_missing(inspector, "knowledge_bases", sa.Column("updated_at", sa.DateTime(), nullable=True))

    _add_column_if_missing(
        inspector,
        "widget_keys",
        sa.Column("environment", sa.String(10), nullable=False, server_default="test"),
    )
    _add_column_if_missing(inspector, "widget_keys", sa.Column("scopes", sa.Text(), nullable=True))
    _add_column_if_missing(
        inspector,
        "widget_keys",
        sa.Column("rate_limit", sa.Integer(), nullable=False, server_default="60"),
    )
    _add_column_if_missing(inspector, "widget_keys", sa.Column("monthly_query_cap", sa.Integer(), nullable=True))
    _add_column_if_missing(
        inspector,
        "widget_keys",
        sa.Column("monthly_queries_used", sa.Integer(), nullable=False, server_default="0"),
    )
    _add_column_if_missing(inspector, "widget_keys", sa.Column("expires_at", sa.DateTime(), nullable=True))
    _add_column_if_missing(inspector, "widget_keys", sa.Column("last_used_at", sa.DateTime(), nullable=True))
    _add_column_if_missing(inspector, "widget_keys", sa.Column("grace_expires_at", sa.DateTime(), nullable=True))

    # 3. Create all Super Admin domain tables idempotently
    for table in AdminBase.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            table.create(bind=bind, checkfirst=True)

    # 4. Add security & lifecycle hardening columns on pre-existing admin tables
    inspector = sa.inspect(bind)
    _add_column_if_missing(inspector, "staff_users", sa.Column("locked_until", sa.DateTime(), nullable=True))
    _add_column_if_missing(inspector, "tenants", sa.Column("pre_suspend_state_json", sa.Text(), nullable=True))
    _add_column_if_missing(inspector, "admin_audit_events", sa.Column("prev_hash", sa.String(64), nullable=True))
    _add_column_if_missing(
        inspector,
        "approval_requests",
        sa.Column("required_approvals", sa.Integer(), nullable=False, server_default="1"),
    )
    _add_column_if_missing(inspector, "approval_requests", sa.Column("approvals_json", sa.Text(), nullable=True))

    # 5. Drop any legacy plan/billing columns if present on existing tables
    inspector = sa.inspect(bind)
    for table_name in inspector.get_table_names():
        existing_cols = {c["name"] for c in inspector.get_columns(table_name)}
        to_drop = sorted(existing_cols & _LEGACY_PLAN_BILLING_COLUMNS)
        if to_drop:
            with op.batch_alter_table(table_name) as batch_op:
                for col_name in to_drop:
                    batch_op.drop_column(col_name)

    # 6. Normalize legacy plan-based targeting rows in feature_flags & rate_limit_rules
    if inspector.has_table("feature_flags"):
        bind.execute(
            sa.text(
                "UPDATE feature_flags SET targeting_mode = 'all', targeting_json = '{}' "
                "WHERE targeting_mode = 'plans'"
            )
        )
    if inspector.has_table("rate_limit_rules"):
        bind.execute(sa.text("DELETE FROM rate_limit_rules WHERE scope = 'plan'"))


def downgrade() -> None:
    """Revert security hardening columns and drop Super Admin tables."""
    import admin.backend.models  # noqa: F401
    from admin.backend.database import AdminBase

    bind = op.get_bind()
    inspector = sa.inspect(bind)

    for table in reversed(AdminBase.metadata.sorted_tables):
        if inspector.has_table(table.name):
            table.drop(bind=bind, checkfirst=True)
