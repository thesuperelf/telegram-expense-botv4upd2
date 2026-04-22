from decimal import Decimal

import pytest

from database.models import WorkspaceMemberRole, WorkspaceMemberStatus, WorkspaceType
from services.expense_service import create_expense
from services.membership_service import add_or_restore_member
from services.user_service import bootstrap_user_context
from services.workspace_service import create_workspace


@pytest.mark.asyncio
async def test_shared_expense_can_store_paid_by_other_member(session) -> None:
    owner_context = await bootstrap_user_context(session, 1001)
    second_user_context = await bootstrap_user_context(session, 2002)
    shared_workspace = await create_workspace(
        session,
        owner_user_id=owner_context.user.id,
        name="Семья",
        workspace_type=WorkspaceType.SHARED,
    )
    await add_or_restore_member(
        session,
        shared_workspace.id,
        second_user_context.user.id,
        role=WorkspaceMemberRole.MEMBER,
        status=WorkspaceMemberStatus.ACTIVE,
    )

    expense = await create_expense(
        session,
        workspace_id=shared_workspace.id,
        created_by_user_id=owner_context.user.id,
        paid_by_user_id=second_user_context.user.id,
        amount=Decimal("245.50"),
        category_name="Еда",
        comment="Ужин",
    )

    assert expense.created_by_user_id == owner_context.user.id
    assert expense.paid_by_user_id == second_user_context.user.id
