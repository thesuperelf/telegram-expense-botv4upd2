import random
import string
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from database.models import Workspace, WorkspaceInvite, WorkspaceMemberRole, WorkspaceMemberStatus
from services.membership_service import add_or_restore_member, get_active_membership
from utils.validators import normalize_invite_code

INVITE_ALPHABET = string.ascii_uppercase + string.digits
INVITE_CODE_LENGTH = 8


class InviteNotFoundError(Exception):
    pass


class InviteExpiredError(Exception):
    pass


class InviteAlreadyUsedError(Exception):
    pass


class InviteAlreadyMemberError(Exception):
    def __init__(self, workspace: Workspace) -> None:
        super().__init__(workspace.name)
        self.workspace = workspace


def _now_like(value: datetime | None) -> datetime:
    now_utc = datetime.now(timezone.utc)
    if value is not None and value.tzinfo is None:
        return now_utc.replace(tzinfo=None)
    return now_utc


async def create_workspace_invite(
    session: AsyncSession,
    *,
    workspace_id: int,
    created_by_user_id: int,
) -> WorkspaceInvite:
    code = await _generate_unique_invite_code(session)
    invite = WorkspaceInvite(
        workspace_id=workspace_id,
        code=code,
        created_by_user_id=created_by_user_id,
    )
    session.add(invite)
    await session.flush()
    return invite


async def accept_invite(
    session: AsyncSession,
    *,
    code: str,
    user_id: int,
) -> Workspace:
    normalized_code = normalize_invite_code(code)
    invite = await session.scalar(
        select(WorkspaceInvite)
        .options(selectinload(WorkspaceInvite.workspace))
        .where(WorkspaceInvite.code == normalized_code)
    )
    if invite is None:
        raise InviteNotFoundError("Код приглашения не найден.")
    if invite.used_at is not None:
        raise InviteAlreadyUsedError("Код приглашения уже использован.")
    if invite.expires_at is not None and invite.expires_at < _now_like(invite.expires_at):
        raise InviteExpiredError("Срок действия приглашения истек.")
    if invite.workspace.archived_at is not None:
        raise InviteExpiredError("Пространство больше недоступно.")

    membership = await get_active_membership(session, invite.workspace_id, user_id)
    if membership is not None:
        raise InviteAlreadyMemberError(invite.workspace)

    await add_or_restore_member(
        session,
        invite.workspace_id,
        user_id,
        role=WorkspaceMemberRole.MEMBER,
        status=WorkspaceMemberStatus.ACTIVE,
    )
    invite.used_by_user_id = user_id
    invite.used_at = _now_like(invite.expires_at)
    await session.flush()
    return invite.workspace


async def _generate_unique_invite_code(session: AsyncSession) -> str:
    for _ in range(20):
        code = "".join(random.choice(INVITE_ALPHABET) for _ in range(INVITE_CODE_LENGTH))
        existing = await session.scalar(select(WorkspaceInvite.id).where(WorkspaceInvite.code == code))
        if existing is None:
            return code
    raise RuntimeError("Не удалось сгенерировать уникальный код приглашения.")
