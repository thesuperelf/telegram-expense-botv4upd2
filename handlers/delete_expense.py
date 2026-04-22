import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from handlers.support import build_delete_prompt, format_expense_card_text, require_message_context, send_main_menu
from keyboards.common import confirm_delete_keyboard, navigation_keyboard
from services.expense_service import delete_expense, get_expense_by_id
from services.membership_service import WorkspacePermissionError, ensure_can_delete_expense
from states.delete_states import DeleteExpenseState

router = Router()
logger = logging.getLogger(__name__)


@router.message(F.text == "Удалить расход")
async def delete_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    prompt = await build_delete_prompt(session, context)
    if prompt is None:
        await send_main_menu(message, context, note="В активном пространстве пока нет расходов для удаления.")
        return

    await state.clear()
    await state.update_data(delete_prompt=prompt)
    await state.set_state(DeleteExpenseState.waiting_expense_id)
    await message.answer(prompt, reply_markup=navigation_keyboard())


@router.message(DeleteExpenseState.waiting_expense_id)
async def delete_choose_id(message: Message, state: FSMContext, session: AsyncSession) -> None:
    if not (message.text or "").isdigit():
        await message.answer("Введите числовой ID расхода.", reply_markup=navigation_keyboard())
        return

    context = await require_message_context(message, session)
    if context is None:
        return

    expense_id = int(message.text)
    expense = await get_expense_by_id(session, context.active_workspace.id, expense_id)
    if expense is None:
        await message.answer("Расход с таким ID не найден в активном пространстве.", reply_markup=navigation_keyboard())
        return

    await state.update_data(expense_id=expense_id)
    await state.set_state(DeleteExpenseState.waiting_confirmation)
    await message.answer(
        "Подтвердите удаление:\n"
        + format_expense_card_text(
            context,
            expense_id=expense.id,
            created_at=expense.created_at,
            amount=expense.amount,
            category_name=expense.category.name,
            comment=expense.comment,
            created_by_telegram_id=expense.created_by_user.telegram_user_id,
            paid_by_telegram_id=expense.paid_by_user.telegram_user_id if expense.paid_by_user else None,
        ),
        reply_markup=confirm_delete_keyboard(),
    )


@router.message(DeleteExpenseState.waiting_confirmation, F.text == "Подтвердить удаление")
async def delete_confirm(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    expense_id = data.get("expense_id")
    if not expense_id:
        await state.clear()
        context = await require_message_context(message, session)
        if context is not None:
            await send_main_menu(message, context, note="Сценарий удаления был сброшен.")
        return

    context = await require_message_context(message, session)
    if context is None:
        return

    expense = await get_expense_by_id(session, context.active_workspace.id, int(expense_id))
    if expense is None:
        await state.clear()
        await send_main_menu(message, context, note="Расход уже недоступен.")
        return

    try:
        ensure_can_delete_expense(context.active_membership, expense, context.user.id)
    except WorkspacePermissionError:
        await state.clear()
        await send_main_menu(
            message,
            context,
            note="Вы можете удалять только собственные расходы, если вы не owner/admin.",
        )
        return

    await delete_expense(session, expense)
    await session.commit()
    await state.clear()
    logger.info(
        "Expense deleted: workspace_id=%s expense_id=%s user_id=%s",
        context.active_workspace.id,
        expense_id,
        message.from_user.id,
    )

    refreshed_context = await require_message_context(message, session)
    if refreshed_context is not None:
        await send_main_menu(message, refreshed_context, note="Расход удален.")
