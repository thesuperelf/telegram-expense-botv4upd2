"""initial workspace schema

Revision ID: 0001_workspace_initial
Revises:
Create Date: 2026-04-22 00:00:00
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa


revision = "0001_workspace_initial"
down_revision = None
branch_labels = None
depends_on = None


workspace_type_enum = sa.Enum("personal", "shared", name="workspace_type", native_enum=False, length=16)
workspace_member_role_enum = sa.Enum(
    "owner",
    "admin",
    "member",
    name="workspace_member_role",
    native_enum=False,
    length=16,
)
workspace_member_status_enum = sa.Enum(
    "active",
    "invited",
    "left",
    name="workspace_member_status",
    native_enum=False,
    length=16,
)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("telegram_user_id", sa.BigInteger(), nullable=False),
        sa.Column("active_workspace_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_users_telegram_user_id", "users", ["telegram_user_id"], unique=True)
    op.create_index("ix_users_active_workspace_id", "users", ["active_workspace_id"], unique=False)

    op.create_table(
        "workspaces",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("type", workspace_type_enum, nullable=False),
        sa.Column("owner_user_id", sa.Integer(), nullable=False),
        sa.Column("default_currency", sa.String(length=10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"]),
    )
    op.create_index("ix_workspaces_owner_user_id", "workspaces", ["owner_user_id"], unique=False)

    op.create_table(
        "workspace_members",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("role", workspace_member_role_enum, nullable=False),
        sa.Column("status", workspace_member_status_enum, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member_user"),
    )
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"], unique=False)
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"], unique=False)
    op.create_index(
        "ix_workspace_member_workspace_status",
        "workspace_members",
        ["workspace_id", "status"],
        unique=False,
    )

    op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("normalized_name", sa.String(length=100), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.UniqueConstraint("workspace_id", "normalized_name", name="uq_workspace_category_name"),
    )
    op.create_index("ix_categories_workspace_id", "categories", ["workspace_id"], unique=False)
    op.create_index("ix_categories_normalized_name", "categories", ["normalized_name"], unique=False)

    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("paid_by_user_id", sa.Integer(), nullable=True),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("comment", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["paid_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"]),
    )
    op.create_index("ix_expenses_workspace_id", "expenses", ["workspace_id"], unique=False)
    op.create_index("ix_expenses_created_by_user_id", "expenses", ["created_by_user_id"], unique=False)
    op.create_index("ix_expenses_paid_by_user_id", "expenses", ["paid_by_user_id"], unique=False)
    op.create_index("ix_expenses_category_id", "expenses", ["category_id"], unique=False)
    op.create_index("ix_expenses_created_at", "expenses", ["created_at"], unique=False)
    op.create_index("ix_expense_workspace_created", "expenses", ["workspace_id", "created_at"], unique=False)

    op.create_table(
        "workspace_invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workspace_id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("used_by_user_id", sa.Integer(), nullable=True),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"]),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["used_by_user_id"], ["users.id"]),
    )
    op.create_index("ix_workspace_invites_workspace_id", "workspace_invites", ["workspace_id"], unique=False)
    op.create_index("ix_workspace_invites_code", "workspace_invites", ["code"], unique=True)
    op.create_index("ix_workspace_invites_created_by_user_id", "workspace_invites", ["created_by_user_id"], unique=False)
    op.create_index("ix_workspace_invites_used_by_user_id", "workspace_invites", ["used_by_user_id"], unique=False)

    with op.batch_alter_table("users") as batch_op:
        batch_op.create_foreign_key(
            "fk_users_active_workspace_id",
            "workspaces",
            ["active_workspace_id"],
            ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("fk_users_active_workspace_id", type_="foreignkey")

    op.drop_index("ix_workspace_invites_used_by_user_id", table_name="workspace_invites")
    op.drop_index("ix_workspace_invites_created_by_user_id", table_name="workspace_invites")
    op.drop_index("ix_workspace_invites_code", table_name="workspace_invites")
    op.drop_index("ix_workspace_invites_workspace_id", table_name="workspace_invites")
    op.drop_table("workspace_invites")

    op.drop_index("ix_expense_workspace_created", table_name="expenses")
    op.drop_index("ix_expenses_created_at", table_name="expenses")
    op.drop_index("ix_expenses_category_id", table_name="expenses")
    op.drop_index("ix_expenses_paid_by_user_id", table_name="expenses")
    op.drop_index("ix_expenses_created_by_user_id", table_name="expenses")
    op.drop_index("ix_expenses_workspace_id", table_name="expenses")
    op.drop_table("expenses")

    op.drop_index("ix_categories_normalized_name", table_name="categories")
    op.drop_index("ix_categories_workspace_id", table_name="categories")
    op.drop_table("categories")

    op.drop_index("ix_workspace_member_workspace_status", table_name="workspace_members")
    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members")
    op.drop_index("ix_workspace_members_workspace_id", table_name="workspace_members")
    op.drop_table("workspace_members")

    op.drop_index("ix_workspaces_owner_user_id", table_name="workspaces")
    op.drop_table("workspaces")

    op.drop_index("ix_users_active_workspace_id", table_name="users")
    op.drop_index("ix_users_telegram_user_id", table_name="users")
    op.drop_table("users")
