from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import joinedload

from database.models import Category, Expense, WorkspaceMember, WorkspaceMemberStatus
from utils.validators import make_normalized_name


class ExpenseCategoryNotFoundError(Exception):
    pass


class ExpensePaidByNotMemberError(Exception):
    pass


async def create_expense(
    session: AsyncSession,
    *,
    workspace_id: int,
    created_by_user_id: int,
    amount: Decimal,
    category_name: str,
    comment: str | None,
    paid_by_user_id: int | None = None,
) -> Expense:
    category = await session.scalar(
        select(Category).where(
            Category.workspace_id == workspace_id,
            Category.normalized_name == make_normalized_name(category_name),
        )
    )
    if category is None:
        raise ExpenseCategoryNotFoundError(category_name)

    payer_user_id = paid_by_user_id or created_by_user_id
    payer_membership = await session.scalar(
        select(WorkspaceMember.id).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == payer_user_id,
            WorkspaceMember.status == WorkspaceMemberStatus.ACTIVE,
        )
    )
    if payer_membership is None:
        raise ExpensePaidByNotMemberError("Указанный плательщик не состоит в workspace.")

    expense = Expense(
        workspace_id=workspace_id,
        created_by_user_id=created_by_user_id,
        paid_by_user_id=payer_user_id,
        category_id=category.id,
        amount=amount,
        comment=comment,
    )
    session.add(expense)
    await session.flush()
    return expense


async def list_recent_expenses(
    session: AsyncSession,
    workspace_id: int,
    *,
    limit: int = 10,
    member_user_id: int | None = None,
) -> list[Expense]:
    query = (
        select(Expense)
        .options(
            joinedload(Expense.category),
            joinedload(Expense.created_by_user),
            joinedload(Expense.paid_by_user),
        )
        .where(Expense.workspace_id == workspace_id)
        .order_by(Expense.created_at.desc(), Expense.id.desc())
        .limit(limit)
    )
    if member_user_id is not None:
        query = query.where(Expense.created_by_user_id == member_user_id)

    result = await session.scalars(query)
    return list(result.all())


async def get_expense_by_id(session: AsyncSession, workspace_id: int, expense_id: int) -> Expense | None:
    return await session.scalar(
        select(Expense)
        .options(
            joinedload(Expense.category),
            joinedload(Expense.created_by_user),
            joinedload(Expense.paid_by_user),
        )
        .where(
            Expense.workspace_id == workspace_id,
            Expense.id == expense_id,
        )
    )


async def delete_expense(session: AsyncSession, expense: Expense) -> None:
    await session.delete(expense)
    await session.flush()
