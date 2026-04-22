from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import Category, Expense
from utils.validators import make_normalized_name, validate_category_name

DEFAULT_CATEGORIES = [
    "Еда",
    "Транспорт",
    "Дом",
    "Здоровье",
    "Развлечения",
    "Подписки",
    "Одежда",
    "Подарки",
    "Другое",
]


class CategoryAlreadyExistsError(Exception):
    pass


class CategoryNotFoundError(Exception):
    pass


class CategoryInUseError(Exception):
    pass


async def ensure_default_categories(session: AsyncSession, workspace_id: int) -> bool:
    existing = await session.scalars(
        select(Category.normalized_name).where(Category.workspace_id == workspace_id)
    )
    existing_names = set(existing.all())
    changed = False

    for name in DEFAULT_CATEGORIES:
        normalized_name = make_normalized_name(name)
        if normalized_name in existing_names:
            continue
        session.add(
            Category(
                workspace_id=workspace_id,
                name=name,
                normalized_name=normalized_name,
                is_default=True,
            )
        )
        changed = True

    if changed:
        await session.flush()
    return changed


async def list_categories(session: AsyncSession, workspace_id: int) -> list[Category]:
    result = await session.scalars(
        select(Category)
        .where(Category.workspace_id == workspace_id)
        .order_by(Category.is_default.desc(), Category.name.asc())
    )
    return list(result.all())


async def create_category(session: AsyncSession, workspace_id: int, name: str) -> Category:
    validated_name = validate_category_name(name)
    normalized_name = make_normalized_name(validated_name)
    existing = await session.scalar(
        select(Category).where(
            Category.workspace_id == workspace_id,
            Category.normalized_name == normalized_name,
        )
    )
    if existing is not None:
        raise CategoryAlreadyExistsError(existing.name)

    category = Category(
        workspace_id=workspace_id,
        name=validated_name,
        normalized_name=normalized_name,
        is_default=False,
    )
    session.add(category)
    await session.flush()
    return category


async def get_category_by_name(session: AsyncSession, workspace_id: int, name: str) -> Category | None:
    return await session.scalar(
        select(Category).where(
            Category.workspace_id == workspace_id,
            Category.normalized_name == make_normalized_name(name),
        )
    )


async def delete_category(session: AsyncSession, workspace_id: int, name: str) -> Category:
    category = await get_category_by_name(session, workspace_id, name)
    if category is None:
        raise CategoryNotFoundError(name)

    used_expense = await session.scalar(
        select(Expense.id).where(Expense.category_id == category.id).limit(1)
    )
    if used_expense is not None:
        raise CategoryInUseError(category.name)

    await session.delete(category)
    await session.flush()
    return category
