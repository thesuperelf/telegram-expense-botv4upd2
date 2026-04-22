from dataclasses import dataclass
from typing import Awaitable, Callable

from aiogram import Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import WorkspaceType
from handlers.support import (
    build_delete_prompt,
    default_stats_filter_label,
    require_message_context,
    send_categories_menu,
    send_expense_category_step,
    send_main_menu,
    send_paid_by_step,
    send_stats_filter_step,
    send_stats_period_step,
    send_workspaces_menu,
)
from keyboards.common import BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT, navigation_keyboard
from keyboards.compare import compare_period_keyboard
from states.category_states import CategoryState
from states.compare_states import CompareRangeState
from states.delete_states import DeleteExpenseState
from states.expense_states import AddExpenseState
from states.stats_states import StatsRangeState
from states.workspace_states import WorkspaceState
from utils.formatting import format_workspace_header

router = Router()


def text_equals(value: str | None, expected: str) -> bool:
    return (value or "").strip().casefold() == expected.casefold()


MoveState = Callable[[FSMContext, AsyncSession, object, dict], Awaitable[None]]
BackResponder = Callable[[Message, FSMContext, AsyncSession, object, dict], Awaitable[None]]


@dataclass(slots=True, frozen=True)
class BackRoute:
    move: MoveState
    responder: BackResponder
    drop_keys: tuple[str, ...] = ()


async def _clear_state(state: FSMContext, session: AsyncSession, context: object, data: dict) -> None:
    await state.clear()


def _set_state(target_state) -> MoveState:
    async def mover(state: FSMContext, session: AsyncSession, context: object, data: dict) -> None:
        await state.set_data(data)
        await state.set_state(target_state)

    return mover


async def _move_expense_comment_back(state: FSMContext, session: AsyncSession, context, data: dict) -> None:
    await state.set_data(data)
    if context.active_workspace.type == WorkspaceType.SHARED:
        await state.set_state(AddExpenseState.waiting_paid_by)
    else:
        await state.set_state(AddExpenseState.waiting_category)


async def _move_stats_period_back(state: FSMContext, session: AsyncSession, context, data: dict) -> None:
    await state.set_data(data)
    if context.active_workspace.type == WorkspaceType.SHARED:
        await state.set_state(StatsRangeState.waiting_filter)
    else:
        await state.clear()


async def _send_stats_menu(message: Message, state: FSMContext, session: AsyncSession, context, data: dict) -> None:
    if context.active_workspace.type == WorkspaceType.SHARED:
        await send_stats_filter_step(message, context)
        return
    await send_main_menu(message, context)


async def _send_compare_menu(message: Message, state: FSMContext, session: AsyncSession, context, data: dict) -> None:
    await message.answer(
        f"{format_workspace_header(context.active_workspace)}\nВыберите вариант сравнения:",
        reply_markup=compare_period_keyboard(),
    )


async def _send_delete_selection(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    context,
    data: dict,
) -> None:
    prompt = await build_delete_prompt(session, context)
    if prompt is None:
        await send_main_menu(message, context, note="В активном пространстве пока нет расходов для удаления.")
        return

    data["delete_prompt"] = prompt
    await state.update_data(delete_prompt=prompt)
    await message.answer(prompt, reply_markup=navigation_keyboard())


async def _send_workspace_name_step(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    context,
    data: dict,
) -> None:
    await message.answer(
        "Введите название нового общего пространства:",
        reply_markup=navigation_keyboard(),
    )


async def _send_workspace_currency_step(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    context,
    data: dict,
) -> None:
    from keyboards.workspaces import workspace_currency_keyboard

    await message.answer(
        "Укажите валюту нового пространства. Например: RUB, USD или EUR.",
        reply_markup=workspace_currency_keyboard(),
    )


async def _send_expense_comment_back(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    context,
    data: dict,
) -> None:
    if context.active_workspace.type == WorkspaceType.SHARED:
        choices = await send_paid_by_step(message, session, context)
        await state.update_data(paid_by_choices=dict(choices))
        return

    await send_expense_category_step(message, session, context)


async def _send_stats_period_back(
    message: Message,
    state: FSMContext,
    session: AsyncSession,
    context,
    data: dict,
) -> None:
    if context.active_workspace.type == WorkspaceType.SHARED:
        await send_stats_filter_step(message, context)
        return
    await send_main_menu(message, context)


BACK_ROUTES: dict[str, BackRoute] = {
    AddExpenseState.waiting_amount.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_main_menu(message, context),
    ),
    AddExpenseState.waiting_category.state: BackRoute(
        move=_set_state(AddExpenseState.waiting_amount),
        responder=lambda message, state, session, context, data: message.answer(
            "Введите сумму расхода. Например: 450 или 450.75",
            reply_markup=navigation_keyboard(),
        ),
        drop_keys=("category",),
    ),
    AddExpenseState.waiting_paid_by.state: BackRoute(
        move=_set_state(AddExpenseState.waiting_category),
        responder=lambda message, state, session, context, data: send_expense_category_step(message, session, context),
        drop_keys=("paid_by_user_id", "paid_by_choices"),
    ),
    AddExpenseState.waiting_comment.state: BackRoute(
        move=_move_expense_comment_back,
        responder=_send_expense_comment_back,
        drop_keys=("paid_by_user_id", "paid_by_choices"),
    ),
    CategoryState.waiting_new_category_name.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_categories_menu(message, context),
    ),
    CategoryState.waiting_delete_category_name.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_categories_menu(message, context),
    ),
    StatsRangeState.waiting_filter.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_main_menu(message, context),
    ),
    StatsRangeState.waiting_member.state: BackRoute(
        move=_set_state(StatsRangeState.waiting_filter),
        responder=lambda message, state, session, context, data: send_stats_filter_step(message, context),
        drop_keys=("stats_member_choices", "stats_member_user_id", "stats_filter_label"),
    ),
    StatsRangeState.waiting_period.state: BackRoute(
        move=_move_stats_period_back,
        responder=_send_stats_period_back,
        drop_keys=("stats_member_choices", "stats_member_user_id", "stats_filter_label"),
    ),
    StatsRangeState.waiting_start_date.state: BackRoute(
        move=_set_state(StatsRangeState.waiting_period),
        responder=lambda message, state, session, context, data: send_stats_period_step(
            message,
            context,
            filter_label=data.get("stats_filter_label") or default_stats_filter_label(context),
        ),
    ),
    StatsRangeState.waiting_end_date.state: BackRoute(
        move=_set_state(StatsRangeState.waiting_start_date),
        responder=lambda message, state, session, context, data: message.answer(
            "Введите дату начала в формате YYYY-MM-DD:",
            reply_markup=navigation_keyboard(),
        ),
        drop_keys=("start_date",),
    ),
    CompareRangeState.waiting_start_date.state: BackRoute(
        move=_clear_state,
        responder=_send_compare_menu,
    ),
    CompareRangeState.waiting_end_date.state: BackRoute(
        move=_set_state(CompareRangeState.waiting_start_date),
        responder=lambda message, state, session, context, data: message.answer(
            "Введите дату начала текущего периода в формате YYYY-MM-DD:",
            reply_markup=navigation_keyboard(),
        ),
        drop_keys=("start_date",),
    ),
    DeleteExpenseState.waiting_expense_id.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_main_menu(
            message,
            context,
            note="Удаление отменено.",
        ),
    ),
    DeleteExpenseState.waiting_confirmation.state: BackRoute(
        move=_set_state(DeleteExpenseState.waiting_expense_id),
        responder=_send_delete_selection,
        drop_keys=("expense_id",),
    ),
    WorkspaceState.waiting_workspace_name.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_workspaces_menu(message, context),
    ),
    WorkspaceState.waiting_workspace_currency.state: BackRoute(
        move=_set_state(WorkspaceState.waiting_workspace_name),
        responder=_send_workspace_name_step,
        drop_keys=("workspace_currency",),
    ),
    WorkspaceState.waiting_join_code.state: BackRoute(
        move=_clear_state,
        responder=lambda message, state, session, context, data: send_workspaces_menu(message, context),
    ),
}


@router.message(StateFilter("*"), lambda message: text_equals(message.text, CANCEL_BUTTON_TEXT))
async def cancel_fsm_action(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return
    await state.clear()
    await send_main_menu(message, context, note="Текущее действие отменено.")


@router.message(StateFilter("*"), lambda message: text_equals(message.text, BACK_BUTTON_TEXT))
async def go_back_in_fsm(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    data = await state.get_data()
    current_state = await state.get_state()
    route = BACK_ROUTES.get(current_state or "")

    if route is None:
        await state.clear()
        await send_main_menu(message, context)
        return

    for key in route.drop_keys:
        data.pop(key, None)

    await route.move(state, session, context, data)
    await route.responder(message, state, session, context, data)


@router.message(lambda message: text_equals(message.text, BACK_BUTTON_TEXT))
async def back_to_main_menu(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return
    await send_main_menu(message, context)


@router.message(lambda message: text_equals(message.text, CANCEL_BUTTON_TEXT))
async def cancel_without_active_state(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return
    await send_main_menu(message, context, note="Сейчас нет активного действия.")
