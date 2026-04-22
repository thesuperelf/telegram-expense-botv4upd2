from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import BigInteger, DateTime, Enum as SqlEnum, ForeignKey, Index, Numeric, String, UniqueConstraint, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class WorkspaceType(str, Enum):
    PERSONAL = "personal"
    SHARED = "shared"


class WorkspaceMemberRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"


class WorkspaceMemberStatus(str, Enum):
    ACTIVE = "active"
    INVITED = "invited"
    LEFT = "left"


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    telegram_user_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    active_workspace_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "workspaces.id",
            name="fk_users_active_workspace_id",
            use_alter=True,
        ),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    active_workspace: Mapped["Workspace | None"] = relationship(
        back_populates="active_users",
        foreign_keys=[active_workspace_id],
        post_update=True,
    )
    owned_workspaces: Mapped[list["Workspace"]] = relationship(
        back_populates="owner",
        foreign_keys="Workspace.owner_user_id",
    )
    memberships: Mapped[list["WorkspaceMember"]] = relationship(back_populates="user")
    created_expenses: Mapped[list["Expense"]] = relationship(
        back_populates="created_by_user",
        foreign_keys="Expense.created_by_user_id",
    )
    paid_expenses: Mapped[list["Expense"]] = relationship(
        back_populates="paid_by_user",
        foreign_keys="Expense.paid_by_user_id",
    )
    created_invites: Mapped[list["WorkspaceInvite"]] = relationship(
        back_populates="created_by_user",
        foreign_keys="WorkspaceInvite.created_by_user_id",
    )
    used_invites: Mapped[list["WorkspaceInvite"]] = relationship(
        back_populates="used_by_user",
        foreign_keys="WorkspaceInvite.used_by_user_id",
    )


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[WorkspaceType] = mapped_column(
        SqlEnum(WorkspaceType, name="workspace_type", native_enum=False, length=16)
    )
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    default_currency: Mapped[str] = mapped_column(String(10), default="RUB")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped[User] = relationship(back_populates="owned_workspaces", foreign_keys=[owner_user_id])
    active_users: Mapped[list[User]] = relationship(
        back_populates="active_workspace",
        foreign_keys="User.active_workspace_id",
    )
    members: Mapped[list["WorkspaceMember"]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    categories: Mapped[list["Category"]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    expenses: Mapped[list["Expense"]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )
    invites: Mapped[list["WorkspaceInvite"]] = relationship(
        back_populates="workspace",
        cascade="all, delete-orphan",
    )


class WorkspaceMember(Base):
    __tablename__ = "workspace_members"
    __table_args__ = (
        UniqueConstraint("workspace_id", "user_id", name="uq_workspace_member_user"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[WorkspaceMemberRole] = mapped_column(
        SqlEnum(WorkspaceMemberRole, name="workspace_member_role", native_enum=False, length=16)
    )
    status: Mapped[WorkspaceMemberStatus] = mapped_column(
        SqlEnum(WorkspaceMemberStatus, name="workspace_member_status", native_enum=False, length=16)
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="memberships")


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("workspace_id", "normalized_name", name="uq_workspace_category_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    normalized_name: Mapped[str] = mapped_column(String(100), index=True)
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped[Workspace] = relationship(back_populates="categories")
    expenses: Mapped[list["Expense"]] = relationship(back_populates="category")


class Expense(Base):
    __tablename__ = "expenses"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), index=True)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    paid_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

    workspace: Mapped[Workspace] = relationship(back_populates="expenses")
    category: Mapped[Category] = relationship(back_populates="expenses")
    created_by_user: Mapped[User] = relationship(
        back_populates="created_expenses",
        foreign_keys=[created_by_user_id],
    )
    paid_by_user: Mapped[User | None] = relationship(
        back_populates="paid_expenses",
        foreign_keys=[paid_by_user_id],
    )


class WorkspaceInvite(Base):
    __tablename__ = "workspace_invites"

    id: Mapped[int] = mapped_column(primary_key=True)
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id"), index=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    used_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    workspace: Mapped[Workspace] = relationship(back_populates="invites")
    created_by_user: Mapped[User] = relationship(
        back_populates="created_invites",
        foreign_keys=[created_by_user_id],
    )
    used_by_user: Mapped[User | None] = relationship(
        back_populates="used_invites",
        foreign_keys=[used_by_user_id],
    )


Index("ix_expense_workspace_created", Expense.workspace_id, Expense.created_at)
Index("ix_workspace_member_workspace_status", WorkspaceMember.workspace_id, WorkspaceMember.status)
