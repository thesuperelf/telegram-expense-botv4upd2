import pytest

from database.models import WorkspaceType
from services.user_service import bootstrap_user_context
from services.workspace_service import create_workspace, set_active_workspace


@pytest.mark.asyncio
async def test_set_active_workspace_updates_user(session) -> None:
    context = await bootstrap_user_context(session, 1001)
    shared_workspace = await create_workspace(
        session,
        owner_user_id=context.user.id,
        name="Общий бюджет",
        workspace_type=WorkspaceType.SHARED,
    )

    selected_workspace = await set_active_workspace(
        session,
        user=context.user,
        workspace_id=shared_workspace.id,
    )

    assert selected_workspace.id == shared_workspace.id
    assert context.user.active_workspace_id == shared_workspace.id
