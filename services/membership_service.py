from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database.models import Expense, User, Workspace, WorkspaceMember, WorkspaceMemberRole, WorkspaceMemberStatus

MANAGER_ROLES = {WorkspaceMemberRole.OWNER, WorkspaceMemberRole.ADMIN}


class WorkspaceMembershipError(Exception):
    pass


class WorkspacePermissionError(Exception):
    pass


class WorkspaceSelfRemovalError(Exception):
    pass


class WorkspaceLastOwnerRemovalError(Exception):
    pass


class WorkspaceOwnerRemovalByAdminError(Exception):
    pass


async def get_active_membership(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> WorkspaceMember | None:
    return await session.scalar(
        select(WorkspaceMember)
        .options(
            selectinload(WorkspaceMember.workspace),
            selectinload(WorkspaceMember.user),
        )
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
            Workspace.archived_at.is_(None),
        )
    )


async def require_active_membership(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> WorkspaceMember:
    membership = await get_active_membership(session, workspace_id, user_id)
    if membership is None:
        raise WorkspaceMembershipError("Пользователь не состоит в активном workspace.")
    return membership


async def add_or_restore_member(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
    *,
    role: WorkspaceMemberRole,
    status: WorkspaceMemberStatus,
) -> tuple[WorkspaceMember, bool]:
    membership = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    changed = False
    if membership is None:
        membership = WorkspaceMember(
            workspace_id=workspace_id,
            user_id=user_id,
            role=role,
            status=status,
        )
        session.add(membership)
        changed = True
    else:
        if membership.role != role:
            membership.role = role
            changed = True
        if membership.status != status:
            membership.status = status
            changed = True

    await session.flush()
    return membership, changed


async def get_workspace_member(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> WorkspaceMember | None:
    return await session.scalar(
        select(WorkspaceMember)
        .options(
            selectinload(WorkspaceMember.workspace),
            selectinload(WorkspaceMember.user),
        )
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )


async def list_user_memberships(session: AsyncSession, user_id: int) -> list[WorkspaceMember]:
    result = await session.scalars(
        select(WorkspaceMember)
        .options(selectinload(WorkspaceMember.workspace))
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(
            WorkspaceMember.user_id == user_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
            Workspace.archived_at.is_(None),
        )
        .order_by(Workspace.created_at.asc(), Workspace.id.asc())
    )
    return list(result.all())


async def list_workspace_members(session: AsyncSession, workspace_id: int) -> list[WorkspaceMember]:
    result = await session.scalars(
        select(WorkspaceMember)
        .options(selectinload(WorkspaceMember.user))
        .where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
        )
        .order_by(WorkspaceMember.created_at.asc(), WorkspaceMember.id.asc())
    )
    return list(result.all())


async def count_active_members(session: AsyncSession, workspace_id: int) -> int:
    count = await session.scalar(
        select(func.count(WorkspaceMember.id)).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
        )
    )
    return int(count or 0)


async def count_active_owners(session: AsyncSession, workspace_id: int) -> int:
    count = await session.scalar(
        select(func.count(WorkspaceMember.id)).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
            WorkspaceMember.role == WorkspaceMemberRole.OWNER,
        )
    )
    return int(count or 0)


async def remove_member(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> bool:
    membership = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )
    if membership is None or membership.status == WorkspaceMemberStatus.LEFT:
        return False

    membership.status = WorkspaceMemberStatus.LEFT

    user = await session.scalar(select(User).where(User.id == user_id))
    if user is not None and user.active_workspace_id == workspace_id:
        fallback_workspace_id = await session.scalar(
            select(WorkspaceMember.workspace_id)
            .where(
                WorkspaceMember.user_id == user_id,
                WorkspaceMember.workspace_id != workspace_id,
                WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
            )
            .limit(1)
        )
        user.active_workspace_id = fallback_workspace_id

    await session.flush()
    return True


def ensure_can_manage_categories(membership: WorkspaceMember) -> None:
    if membership.role not in MANAGER_ROLES:
        raise WorkspacePermissionError("Недостаточно прав для управления категориями.")


def ensure_can_invite_members(membership: WorkspaceMember) -> None:
    if membership.role not in MANAGER_ROLES:
        raise WorkspacePermissionError("Недостаточно прав для приглашения участников.")


def ensure_can_manage_members(membership: WorkspaceMember) -> None:
    if membership.role != WorkspaceMemberRole.OWNER:
        raise WorkspacePermissionError("Только owner может управлять участниками.")


def ensure_can_remove_member(
    actor_membership: WorkspaceMember,
    target_membership: WorkspaceMember,
    *,
    active_owner_count: int,
) -> None:
    if actor_membership.role not in MANAGER_ROLES:
        raise WorkspacePermissionError("Недостаточно прав для удаления участника.")
    if actor_membership.user_id == target_membership.user_id:
        raise WorkspaceSelfRemovalError("Нельзя удалить самого себя из workspace этим действием.")
    if actor_membership.role == WorkspaceMemberRole.ADMIN and target_membership.role == WorkspaceMemberRole.OWNER:
        raise WorkspaceOwnerRemovalByAdminError("Admin не может удалить owner.")
    if (
        target_membership.role == WorkspaceMemberRole.OWNER
        and active_owner_count <= 1
    ):
        raise WorkspaceLastOwnerRemovalError("Нельзя удалить последнего owner в workspace.")


def ensure_can_delete_expense(membership: WorkspaceMember, expense: Expense, current_user_id: int) -> None:
    if membership.role in MANAGER_ROLES:
        return
    if expense.created_by_user_id == current_user_id:
        return
    raise WorkspacePermissionError("Вы можете удалять только собственные расходы.")
