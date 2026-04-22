from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import User, Workspace, WorkspaceMember
from services.membership_service import require_active_membership
from services.workspace_service import ensure_active_workspace, ensure_personal_workspace


@dataclass(slots=True)
class UserContext:
    user: User
    active_workspace: Workspace
    active_membership: WorkspaceMember
    changed: bool = False


class UserContextNotFoundError(Exception):
    pass


async def get_or_create_user(session: AsyncSession, telegram_user_id: int) -> tuple[User, bool]:
    user = await session.scalar(select(User).where(User.telegram_user_id == telegram_user_id))
    if user is not None:
        return user, False

    user = User(telegram_user_id=telegram_user_id)
    session.add(user)
    await session.flush()
    return user, True


async def bootstrap_user_context(session: AsyncSession, telegram_user_id: int) -> UserContext:
    user, user_changed = await get_or_create_user(session, telegram_user_id)
    personal_workspace, personal_changed = await ensure_personal_workspace(session, user.id)
    active_workspace, active_membership, active_changed = await ensure_active_workspace(
        session=session,
        user=user,
        personal_workspace=personal_workspace,
    )
    return UserContext(
        user=user,
        active_workspace=active_workspace,
        active_membership=active_membership,
        changed=user_changed or personal_changed or active_changed,
    )


async def get_user_context(session: AsyncSession, telegram_user_id: int) -> UserContext:
    user = await session.scalar(select(User).where(User.telegram_user_id == telegram_user_id))
    if user is None or user.active_workspace_id is None:
        raise UserContextNotFoundError("Пользователь еще не инициализирован.")

    active_membership = await require_active_membership(session, user.active_workspace_id, user.id)
    return UserContext(
        user=user,
        active_workspace=active_membership.workspace,
        active_membership=active_membership,
        changed=False,
    )
