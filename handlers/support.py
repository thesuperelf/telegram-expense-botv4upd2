from collections import OrderedDict

from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import WorkspaceMemberRole, WorkspaceType
from keyboards.categories import categories_choice_keyboard, categories_menu_keyboard
from keyboards.expenses import paid_by_keyboard
from keyboards.main_menu import get_main_menu
from keyboards.stats import stats_filter_keyboard, stats_member_keyboard, stats_period_keyboard
from keyboards.workspaces import workspaces_menu_keyboard
from services.category_service import list_categories
from services.expense_service import list_recent_expenses
from services.membership_service import MANAGER_ROLES, list_workspace_members
from services.user_service import (
    UserContext,
    UserContextNotFoundError,
    bootstrap_user_context,
    get_user_context,
)
from utils.formatting import (
    format_amount,
    format_dt,
    format_main_menu_text,
    format_member_choice_label,
    format_user_label,
    format_workspace_header,
)


def user_can_manage_categories(context: UserContext) -> bool:
    return context.active_membership.role in MANAGER_ROLES


def user_can_manage_members(context: UserContext) -> bool:
    return context.active_membership.role == WorkspaceMemberRole.OWNER


async def require_message_context(
    message: Message,
    session: AsyncSession,
    *,
    bootstrap: bool = False,
) -> UserContext | None:
    try:
        if bootstrap:
            return await bootstrap_user_context(session, message.from_user.id)
        return await get_user_context(session, message.from_user.id)
    except UserContextNotFoundError:
        await message.answer(
            "Сначала отправьте /start, чтобы бот создал ваше личное пространство.",
            reply_markup=get_main_menu(),
        )
        return None


async def require_callback_context(
    callback: CallbackQuery,
    session: AsyncSession,
    *,
    bootstrap: bool = False,
) -> UserContext | None:
    try:
        if bootstrap:
            return await bootstrap_user_context(session, callback.from_user.id)
        return await get_user_context(session, callback.from_user.id)
    except UserContextNotFoundError:
        await callback.answer("Сначала отправьте /start", show_alert=True)
        if callback.message is not None:
            await callback.message.answer(
                "Сначала отправьте /start, чтобы бот создал ваше личное пространство.",
                reply_markup=get_main_menu(),
            )
        return None


async def send_main_menu(
    message: Message,
    context: UserContext,
    *,
    note: str | None = None,
) -> None:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_main_menu_text(context.active_workspace))
    await message.answer("\n\n".join(lines), reply_markup=get_main_menu())


async def send_workspaces_menu(
    message: Message,
    context: UserContext,
    *,
    note: str | None = None,
) -> None:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Раздел пространств. Выберите действие ниже.")
    await message.answer("\n".join(lines), reply_markup=workspaces_menu_keyboard())


async def send_categories_menu(
    message: Message,
    context: UserContext,
    *,
    note: str | None = None,
) -> None:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Раздел категорий.")
    await message.answer(
        "\n".join(lines),
        reply_markup=categories_menu_keyboard(can_manage=user_can_manage_categories(context)),
    )


async def send_expense_category_step(
    message: Message,
    session: AsyncSession,
    context: UserContext,
    *,
    note: str | None = None,
) -> None:
    categories = await list_categories(session, context.active_workspace.id)
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Выберите категорию расхода:")
    await message.answer(
        "\n".join(lines),
        reply_markup=categories_choice_keyboard([category.name for category in categories]),
    )


async def get_workspace_member_choices(
    session: AsyncSession,
    context: UserContext,
) -> OrderedDict[str, int]:
    members = await list_workspace_members(session, context.active_workspace.id)
    choices: OrderedDict[str, int] = OrderedDict()
    choices["Я"] = context.user.id

    for member in members:
        if member.user_id == context.user.id:
            continue
        label = format_member_choice_label(
            member.user.telegram_user_id,
            context.user.telegram_user_id,
        )
        choices[label] = member.user_id

    return choices


async def send_paid_by_step(
    message: Message,
    session: AsyncSession,
    context: UserContext,
    *,
    note: str | None = None,
) -> OrderedDict[str, int]:
    choices = await get_workspace_member_choices(session, context)
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Кто оплатил этот расход?")
    await message.answer(
        "\n".join(lines),
        reply_markup=paid_by_keyboard(list(choices.keys())),
    )
    return choices


async def send_stats_filter_step(
    message: Message,
    context: UserContext,
    *,
    note: str | None = None,
) -> None:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Выберите фильтр статистики:")
    await message.answer("\n".join(lines), reply_markup=stats_filter_keyboard())


async def send_stats_member_step(
    message: Message,
    session: AsyncSession,
    context: UserContext,
    *,
    note: str | None = None,
) -> OrderedDict[str, int]:
    choices = await get_workspace_member_choices(session, context)
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Выберите участника для статистики:")
    await message.answer(
        "\n".join(lines),
        reply_markup=stats_member_keyboard(list(choices.keys())),
    )
    return choices


async def send_stats_period_step(
    message: Message,
    context: UserContext,
    *,
    filter_label: str,
    note: str | None = None,
) -> None:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append(f"Фильтр: {filter_label}")
    lines.append("Выберите период для статистики:")
    await message.answer("\n".join(lines), reply_markup=stats_period_keyboard())


def format_expense_card_text(
    context: UserContext,
    *,
    expense_id: int,
    created_at,
    amount,
    category_name: str,
    comment: str | None,
    created_by_telegram_id: int,
    paid_by_telegram_id: int | None,
) -> str:
    lines = [
        f"ID: {expense_id}",
        f"Дата: {format_dt(created_at)}",
        f"Сумма: {format_amount(amount, context.active_workspace.default_currency)}",
        f"Категория: {category_name}",
        f"Добавил: {format_user_label(created_by_telegram_id, context.user.telegram_user_id)}",
    ]
    if paid_by_telegram_id is not None:
        lines.append(f"Оплатил: {format_user_label(paid_by_telegram_id, context.user.telegram_user_id)}")
    if comment:
        lines.append(f"Комментарий: {comment}")
    return "\n".join(lines)


def format_expense_inline_text(
    context: UserContext,
    *,
    expense_id: int,
    created_at,
    amount,
    category_name: str,
    created_by_telegram_id: int,
    paid_by_telegram_id: int | None,
) -> str:
    paid_part = ""
    if paid_by_telegram_id is not None and paid_by_telegram_id != created_by_telegram_id:
        paid_part = f" | оплатил: {format_user_label(paid_by_telegram_id, context.user.telegram_user_id)}"

    return (
        f"ID: {expense_id} | {format_dt(created_at)} | "
        f"{format_amount(amount, context.active_workspace.default_currency)} | "
        f"{category_name} | добавил: {format_user_label(created_by_telegram_id, context.user.telegram_user_id)}"
        f"{paid_part}"
    )


async def build_delete_prompt(session: AsyncSession, context: UserContext) -> str | None:
    member_filter = None if context.active_membership.role in MANAGER_ROLES else context.user.id
    expenses = await list_recent_expenses(
        session,
        context.active_workspace.id,
        limit=10,
        member_user_id=member_filter,
    )
    if not expenses:
        return None

    lines = [
        format_workspace_header(context.active_workspace),
        "Введите ID расхода для удаления. Показаны последние доступные вам записи:",
    ]
    for expense in expenses:
        lines.append(
            format_expense_inline_text(
                context,
                expense_id=expense.id,
                created_at=expense.created_at,
                amount=expense.amount,
                category_name=expense.category.name,
                created_by_telegram_id=expense.created_by_user.telegram_user_id,
                paid_by_telegram_id=expense.paid_by_user.telegram_user_id if expense.paid_by_user else None,
            )
        )
    return "\n".join(lines)


def default_stats_filter_label(context: UserContext) -> str:
    if context.active_workspace.type == WorkspaceType.PERSONAL:
        return "Только мои расходы"
    return "Все участники"
