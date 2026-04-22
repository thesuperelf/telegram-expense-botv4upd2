import pytest

from database.models import WorkspaceType
from services.invite_service import accept_invite, create_workspace_invite
from services.membership_service import get_active_membership
from services.user_service import bootstrap_user_context
from services.workspace_service import create_workspace


@pytest.mark.asyncio
async def test_accept_invite_adds_member(session) -> None:
    owner_context = await bootstrap_user_context(session, 1001)
    shared_workspace = await create_workspace(
        session,
        owner_user_id=owner_context.user.id,
        name="Семья",
        workspace_type=WorkspaceType.SHARED,
    )
    invite = await create_workspace_invite(
        session,
        workspace_id=shared_workspace.id,
        created_by_user_id=owner_context.user.id,
    )

    second_user_context = await bootstrap_user_context(session, 2002)
    accepted_workspace = await accept_invite(
        session,
        code=invite.code,
        user_id=second_user_context.user.id,
    )
    membership = await get_active_membership(session, shared_workspace.id, second_user_context.user.id)

    assert accepted_workspace.id == shared_workspace.id
    assert membership is not None
