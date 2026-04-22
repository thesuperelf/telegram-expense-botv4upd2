from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database.models import User, Workspace, WorkspaceMember, WorkspaceMemberRole, WorkspaceMemberStatus, WorkspaceType
from services.category_service import ensure_default_categories
from services.membership_service import (
    WorkspaceMembershipError,
    add_or_restore_member,
    list_user_memberships,
    require_active_membership,
)
from utils.validators import DEFAULT_WORKSPACE_CURRENCY, parse_currency, validate_workspace_name

PERSONAL_WORKSPACE_NAME = "Личное пространство"


class WorkspaceNotFoundError(Exception):
    pass


async def create_workspace(
    session: AsyncSession,
    *,
    owner_user_id: int,
    name: str,
    workspace_type: WorkspaceType,
    default_currency: str = DEFAULT_WORKSPACE_CURRENCY,
) -> Workspace:
    workspace = Workspace(
        name=validate_workspace_name(name),
        type=workspace_type,
        owner_user_id=owner_user_id,
        default_currency=parse_currency(default_currency),
    )
    session.add(workspace)
    await session.flush()

    await add_or_restore_member(
        session,
        workspace.id,
        owner_user_id,
        role=WorkspaceMemberRole.OWNER,
        status=WorkspaceMemberStatus.ACTIVE,
    )
    await ensure_default_categories(session, workspace.id)
    return workspace


async def ensure_personal_workspace(session: AsyncSession, user_id: int) -> tuple[Workspace, bool]:
    workspace = await session.scalar(
        select(Workspace).where(
            Workspace.owner_user_id == user_id,
            Workspace.type == WorkspaceType.PERSONAL,
            Workspace.archived_at.is_(None),
        )
    )
    changed = False
    if workspace is None:
        workspace = await create_workspace(
            session,
            owner_user_id=user_id,
            name=PERSONAL_WORKSPACE_NAME,
            workspace_type=WorkspaceType.PERSONAL,
        )
        changed = True
    else:
        _, member_changed = await add_or_restore_member(
            session,
            workspace.id,
            user_id,
            role=WorkspaceMemberRole.OWNER,
            status=WorkspaceMemberStatus.ACTIVE,
        )
        categories_changed = await ensure_default_categories(session, workspace.id)
        changed = member_changed or categories_changed

    return workspace, changed


async def ensure_active_workspace(
    session: AsyncSession,
    *,
    user: User,
    personal_workspace: Workspace,
) -> tuple[Workspace, WorkspaceMember, bool]:
    if user.active_workspace_id is not None:
        active_membership = await require_active_membership_safe(session, user.active_workspace_id, user.id)
        if active_membership is not None:
            return active_membership.workspace, active_membership, False

    personal_membership = await require_active_membership(session, personal_workspace.id, user.id)
    user.active_workspace_id = personal_workspace.id
    await session.flush()
    return personal_workspace, personal_membership, True


async def require_active_membership_safe(
    session: AsyncSession,
    workspace_id: int,
    user_id: int,
) -> WorkspaceMember | None:
    try:
        return await require_active_membership(session, workspace_id, user_id)
    except WorkspaceMembershipError:
        return None


async def get_workspace_by_id(session: AsyncSession, workspace_id: int) -> Workspace | None:
    return await session.scalar(
        select(Workspace)
        .options(selectinload(Workspace.owner))
        .where(
            Workspace.id == workspace_id,
            Workspace.archived_at.is_(None),
        )
    )


async def set_active_workspace(
    session: AsyncSession,
    *,
    user: User,
    workspace_id: int,
) -> Workspace:
    membership = await require_active_membership(session, workspace_id, user.id)
    if user.active_workspace_id != workspace_id:
        user.active_workspace_id = workspace_id
        await session.flush()
    return membership.workspace


async def list_user_workspaces(session: AsyncSession, user_id: int) -> list[WorkspaceMember]:
    return await list_user_memberships(session, user_id)
