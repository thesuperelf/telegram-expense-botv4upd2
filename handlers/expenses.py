import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import WorkspaceType
from handlers.support import (
    format_expense_card_text,
    require_message_context,
    send_expense_category_step,
    send_main_menu,
    send_paid_by_step,
)
from keyboards.common import SKIP_BUTTON_TEXT, navigation_keyboard, skip_keyboard
from keyboards.main_menu import get_main_menu
from services.category_service import list_categories
from services.expense_service import (
    ExpenseCategoryNotFoundError,
    ExpensePaidByNotMemberError,
    create_expense,
    list_recent_expenses,
)
from states.expense_states import AddExpenseState
from utils.formatting import format_workspace_header
from utils.validators import make_normalized_name, parse_amount

router = Router()
logger = logging.getLogger(__name__)


@router.message(F.text == "Добавить расход")
async def add_expense_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    await state.clear()
    await state.set_state(AddExpenseState.waiting_amount)
    logger.info("Expense flow started: user_id=%s workspace_id=%s", message.from_user.id, context.active_workspace.id)
    await message.answer(
        f"{format_workspace_header(context.active_workspace)}\n"
        "Введите сумму расхода. Например: 450 или 450.75",
        reply_markup=navigation_keyboard(),
    )


@router.message(AddExpenseState.waiting_amount)
async def add_expense_amount(message: Message, state: FSMContext, session: AsyncSession) -> None:
    try:
        amount = parse_amount(message.text or "")
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=navigation_keyboard())
        return

    context = await require_message_context(message, session)
    if context is None:
        return

    await state.update_data(amount=str(amount))
    await state.set_state(AddExpenseState.waiting_category)
    await send_expense_category_step(message, session, context)


@router.message(AddExpenseState.waiting_category)
async def add_expense_category(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    categories = await list_categories(session, context.active_workspace.id)
    category_map = {make_normalized_name(category.name): category.name for category in categories}
    selected_category = category_map.get(make_normalized_name(message.text or ""))
    if selected_category is None:
        await send_expense_category_step(
            message,
            session,
            context,
            note="Не удалось определить категорию. Выберите ее кнопкой или введите точное название.",
        )
        return

    await state.update_data(category=selected_category)
    if context.active_workspace.type == WorkspaceType.PERSONAL:
        await state.update_data(paid_by_user_id=context.user.id)
        await state.set_state(AddExpenseState.waiting_comment)
        await message.answer(
            f"{format_workspace_header(context.active_workspace)}\n"
            "Введите комментарий или нажмите «Пропустить».",
            reply_markup=skip_keyboard(),
        )
        return

    choices = await send_paid_by_step(message, session, context)
    await state.update_data(paid_by_choices=dict(choices))
    await state.set_state(AddExpenseState.waiting_paid_by)


@router.message(AddExpenseState.waiting_paid_by)
async def add_expense_paid_by(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    data = await state.get_data()
    choices = data.get("paid_by_choices", {})
    paid_by_user_id = choices.get((message.text or "").strip())
    if paid_by_user_id is None:
        refreshed_choices = await send_paid_by_step(
            message,
            session,
            context,
            note="Выберите участника кнопкой из списка.",
        )
        await state.update_data(paid_by_choices=dict(refreshed_choices))
        return

    await state.update_data(paid_by_user_id=paid_by_user_id)
    await state.set_state(AddExpenseState.waiting_comment)
    await message.answer(
        f"{format_workspace_header(context.active_workspace)}\n"
        "Введите комментарий или нажмите «Пропустить».",
        reply_markup=skip_keyboard(),
    )


@router.message(AddExpenseState.waiting_comment)
async def add_expense_comment(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    amount_value = data.get("amount")
    category_name = data.get("category")
    paid_by_user_id = data.get("paid_by_user_id")
    if not amount_value or not category_name:
        await state.clear()
        context = await require_message_context(message, session)
        if context is not None:
            await send_main_menu(message, context, note="Сценарий добавления расхода был сброшен.")
        return

    try:
        amount = parse_amount(amount_value)
    except ValueError:
        await state.clear()
        context = await require_message_context(message, session)
        if context is not None:
            await send_main_menu(message, context, note="Не удалось повторно прочитать сумму. Начните заново.")
        return

    comment_text = (message.text or "").strip()
    comment = None if comment_text == SKIP_BUTTON_TEXT else comment_text or None

    context = await require_message_context(message, session)
    if context is None:
        return

    try:
        expense = await create_expense(
            session,
            workspace_id=context.active_workspace.id,
            created_by_user_id=context.user.id,
            amount=amount,
            category_name=category_name,
            comment=comment,
            paid_by_user_id=int(paid_by_user_id) if paid_by_user_id is not None else context.user.id,
        )
    except ExpenseCategoryNotFoundError:
        await state.clear()
        await send_main_menu(
            message,
            context,
            note="Категория больше недоступна. Начните добавление расхода заново.",
        )
        return
    except ExpensePaidByNotMemberError:
        await state.clear()
        await send_main_menu(
            message,
            context,
            note="Указанный плательщик больше не состоит в этом пространстве. Начните заново.",
        )
        return

    await session.commit()
    await session.refresh(expense)
    await state.clear()

    logger.info(
        "Expense created: user_id=%s workspace_id=%s expense_id=%s",
        message.from_user.id,
        context.active_workspace.id,
        expense.id,
    )
    await message.answer(
        "Расход сохранен:\n"
        + format_expense_card_text(
            context,
            expense_id=expense.id,
            created_at=expense.created_at,
            amount=expense.amount,
            category_name=category_name,
            comment=expense.comment,
            created_by_telegram_id=context.user.telegram_user_id,
            paid_by_telegram_id=expense.paid_by_user.telegram_user_id if expense.paid_by_user else None,
        ),
        reply_markup=get_main_menu(),
    )


@router.message(F.text == "Последние расходы")
async def show_last_expenses(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    expenses = await list_recent_expenses(session, context.active_workspace.id, limit=10)
    if not expenses:
        await send_main_menu(message, context, note="В активном пространстве пока нет расходов.")
        return

    lines = [format_workspace_header(context.active_workspace), "Последние 10 расходов:"]
    for expense in expenses:
        lines.append(
            "\n"
            + format_expense_card_text(
                context,
                expense_id=expense.id,
                created_at=expense.created_at,
                amount=expense.amount,
                category_name=expense.category.name,
                comment=expense.comment,
                created_by_telegram_id=expense.created_by_user.telegram_user_id,
                paid_by_telegram_id=expense.paid_by_user.telegram_user_id if expense.paid_by_user else None,
            )
        )

    await message.answer("\n".join(lines), reply_markup=get_main_menu())
