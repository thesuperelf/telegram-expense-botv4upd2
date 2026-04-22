import pytest

from database.models import WorkspaceMemberRole, WorkspaceType
from services.category_service import list_categories
from services.user_service import bootstrap_user_context


@pytest.mark.asyncio
async def test_bootstrap_creates_personal_workspace(session) -> None:
    context = await bootstrap_user_context(session, 1001)

    assert context.user.telegram_user_id == 1001
    assert context.active_workspace.type == WorkspaceType.PERSONAL
    assert context.active_membership.role == WorkspaceMemberRole.OWNER
    assert context.user.active_workspace_id == context.active_workspace.id

    categories = await list_categories(session, context.active_workspace.id)
    assert categories
