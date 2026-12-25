"""Phase 2: Add app_settings and setting_audit_logs tables.

Revision ID: d4e8f9a1b2c3
Revises: c07abb0ee3fa
Create Date: 2026-12-15 11:35:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "d4e8f9a1b2c3"
down_revision = "c07abb0ee3fa"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if "app_settings" not in tables:
        op.create_table(
            "app_settings",
            sa.Column("key", sa.String(length=80), nullable=False),
            sa.Column("value_json", sa.Text(), nullable=False),
            sa.Column("value_type", sa.String(length=20), nullable=False),
            sa.Column("category", sa.String(length=40), nullable=False),
            sa.Column("label", sa.String(length=120), nullable=False),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("min_val", sa.Float(), nullable=True),
            sa.Column("max_val", sa.Float(), nullable=True),
            sa.Column("allowed_json", sa.Text(), nullable=True),
            sa.Column("updated_by", sa.String(length=60), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("key"),
        )

    if "setting_audit_logs" not in tables:
        op.create_table(
            "setting_audit_logs",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("setting_key", sa.String(length=100), nullable=False),
            sa.Column("old_value_json", sa.Text(), nullable=False),
            sa.Column("new_value_json", sa.Text(), nullable=False),
            sa.Column("changed_by", sa.String(length=60), nullable=False),
            sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index(
            op.f("ix_setting_audit_logs_setting_key"),
            "setting_audit_logs",
            ["setting_key"],
            unique=False,
        )


def downgrade() -> None:
    op.drop_index(op.f("ix_setting_audit_logs_setting_key"), table_name="setting_audit_logs")
    op.drop_table("setting_audit_logs")
    op.drop_table("app_settings")
