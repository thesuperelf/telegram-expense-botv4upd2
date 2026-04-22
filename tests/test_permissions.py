import pytest
from decimal import Decimal

from database.models import WorkspaceMemberRole, WorkspaceMemberStatus, WorkspaceType
from services.expense_service import create_expense
from services.membership_service import (
    WorkspacePermissionError,
    add_or_restore_member,
    ensure_can_delete_expense,
    get_active_membership,
)
from services.user_service import bootstrap_user_context
from services.workspace_service import create_workspace


@pytest.mark.asyncio
async def test_member_cannot_delete_foreign_expense(session) -> None:
    owner_context = await bootstrap_user_context(session, 1001)
    member_context = await bootstrap_user_context(session, 2002)
    shared_workspace = await create_workspace(
        session,
        owner_user_id=owner_context.user.id,
        name="Семья",
        workspace_type=WorkspaceType.SHARED,
    )
    await add_or_restore_member(
        session,
        shared_workspace.id,
        member_context.user.id,
        role=WorkspaceMemberRole.MEMBER,
        status=WorkspaceMemberStatus.ACTIVE,
    )

    expense = await create_expense(
        session,
        workspace_id=shared_workspace.id,
        created_by_user_id=owner_context.user.id,
        amount=Decimal("10.00"),
        category_name="Еда",
        comment=None,
        paid_by_user_id=owner_context.user.id,
    )
    member_membership = await get_active_membership(session, shared_workspace.id, member_context.user.id)
    assert member_membership is not None

    with pytest.raises(WorkspacePermissionError):
        ensure_can_delete_expense(member_membership, expense, member_context.user.id)
