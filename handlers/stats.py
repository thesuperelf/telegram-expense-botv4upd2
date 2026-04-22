from datetime import date, timedelta

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import WorkspaceType
from handlers.support import (
    default_stats_filter_label,
    format_expense_inline_text,
    require_message_context,
    send_main_menu,
    send_stats_filter_step,
    send_stats_member_step,
    send_stats_period_step,
)
from keyboards.common import navigation_keyboard
from services.stats_service import get_stats
from states.stats_states import StatsRangeState
from utils.formatting import format_amount, format_workspace_header
from utils.validators import parse_date

router = Router()

QUICK_PERIODS = {"Сегодня", "7 дней", "30 дней", "Этот месяц"}


async def send_stats(
    message: Message,
    session: AsyncSession,
    *,
    member_user_id: int | None,
    filter_label: str,
    date_from: date,
    date_to: date,
) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    stats = await get_stats(
        session,
        workspace_id=context.active_workspace.id,
        date_from=date_from,
        date_to=date_to,
        member_user_id=member_user_id,
    )

    lines = [
        format_workspace_header(context.active_workspace),
        f"Фильтр: {filter_label}",
        f"Статистика за период {date_from:%d.%m.%Y} — {date_to:%d.%m.%Y}",
        f"Общая сумма: {format_amount(stats.total, context.active_workspace.default_currency)}",
        f"Операций: {stats.operations_count}",
        "",
        "По категориям:",
    ]

    if stats.categories:
        for item in stats.categories:
            lines.append(
                f"• {item.category}: {format_amount(item.total, context.active_workspace.default_currency)} ({item.percent:.1f}%)"
            )
    else:
        lines.append("• Нет данных")

    lines.extend(["", "Последние расходы в периоде:"])
    if stats.recent_expenses:
        for expense in stats.recent_expenses:
            lines.append(
                "• "
                + format_expense_inline_text(
                    context,
                    expense_id=expense.id,
                    created_at=expense.created_at,
                    amount=expense.amount,
                    category_name=expense.category.name,
                    created_by_telegram_id=expense.created_by_user.telegram_user_id,
                    paid_by_telegram_id=expense.paid_by_user.telegram_user_id if expense.paid_by_user else None,
                )
            )
    else:
        lines.append("• Нет расходов")

    await message.answer("\n".join(lines))


def _resolve_quick_period(period_text: str) -> tuple[date, date]:
    today = date.today()
    if period_text == "Сегодня":
        return today, today
    if period_text == "7 дней":
        return today - timedelta(days=6), today
    if period_text == "30 дней":
        return today - timedelta(days=29), today

    return today.replace(day=1), today


@router.message(F.text == "Статистика")
async def stats_menu(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    context = await require_message_context(message, session)
    if context is None:
        return

    if context.active_workspace.type == WorkspaceType.PERSONAL:
        filter_label = default_stats_filter_label(context)
        await state.update_data(stats_member_user_id=context.user.id, stats_filter_label=filter_label)
        await state.set_state(StatsRangeState.waiting_period)
        await send_stats_period_step(message, context, filter_label=filter_label)
        return

    await state.set_state(StatsRangeState.waiting_filter)
    await send_stats_filter_step(message, context)


@router.message(StatsRangeState.waiting_filter)
async def stats_filter_selected(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    text = (message.text or "").strip()
    if text == "Все участники":
        await state.update_data(stats_member_user_id=None, stats_filter_label="Все участники")
        await state.set_state(StatsRangeState.waiting_period)
        await send_stats_period_step(message, context, filter_label="Все участники")
        return

    if text == "Только мои расходы":
        await state.update_data(stats_member_user_id=context.user.id, stats_filter_label="Только мои расходы")
        await state.set_state(StatsRangeState.waiting_period)
        await send_stats_period_step(message, context, filter_label="Только мои расходы")
        return

    if text == "Выбрать участника":
        choices = await send_stats_member_step(message, session, context)
        await state.update_data(stats_member_choices=dict(choices))
        await state.set_state(StatsRangeState.waiting_member)
        return

    await send_stats_filter_step(message, context, note="Выберите фильтр кнопкой из списка.")


@router.message(StatsRangeState.waiting_member)
async def stats_member_selected(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    data = await state.get_data()
    choices: dict[str, int] = data.get("stats_member_choices", {})
    selected_user_id = choices.get((message.text or "").strip())
    if selected_user_id is None:
        refreshed_choices = await send_stats_member_step(
            message,
            session,
            context,
            note="Выберите участника кнопкой из списка.",
        )
        await state.update_data(stats_member_choices=dict(refreshed_choices))
        return

    selected_label = (message.text or "").strip()
    await state.update_data(
        stats_member_user_id=selected_user_id,
        stats_filter_label=f"Участник: {selected_label}",
    )
    await state.set_state(StatsRangeState.waiting_period)
    await send_stats_period_step(message, context, filter_label=f"Участник: {selected_label}")


@router.message(StatsRangeState.waiting_period, F.text.in_(QUICK_PERIODS))
async def handle_quick_stats(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    member_user_id = data.get("stats_member_user_id")
    filter_label = data.get("stats_filter_label") or "Все участники"
    start, end = _resolve_quick_period(message.text or "")

    await send_stats(
        message,
        session,
        member_user_id=member_user_id,
        filter_label=filter_label,
        date_from=start,
        date_to=end,
    )
    await state.clear()


@router.message(StatsRangeState.waiting_period, F.text == "Произвольный диапазон")
async def custom_stats_start(message: Message, state: FSMContext) -> None:
    await state.set_state(StatsRangeState.waiting_start_date)
    await message.answer(
        "Введите дату начала в формате YYYY-MM-DD:",
        reply_markup=navigation_keyboard(),
    )


@router.message(StatsRangeState.waiting_start_date)
async def custom_stats_start_date(message: Message, state: FSMContext) -> None:
    start = parse_date(message.text or "")
    if start is None:
        await message.answer("Неверный формат даты. Пример: 2026-04-01", reply_markup=navigation_keyboard())
        return

    await state.update_data(start_date=start.isoformat())
    await state.set_state(StatsRangeState.waiting_end_date)
    await message.answer(
        "Введите дату конца в формате YYYY-MM-DD:",
        reply_markup=navigation_keyboard(),
    )


@router.message(StatsRangeState.waiting_end_date)
async def custom_stats_end_date(message: Message, state: FSMContext, session: AsyncSession) -> None:
    end = parse_date(message.text or "")
    data = await state.get_data()
    start = parse_date(data.get("start_date", ""))

    if start is None or end is None:
        await state.clear()
        context = await require_message_context(message, session)
        if context is not None:
            await send_main_menu(message, context, note="Ошибка дат. Начните сценарий статистики заново.")
        return
    if end < start:
        await message.answer("Дата конца не может быть раньше даты начала.", reply_markup=navigation_keyboard())
        return

    await send_stats(
        message,
        session,
        member_user_id=data.get("stats_member_user_id"),
        filter_label=data.get("stats_filter_label") or "Все участники",
        date_from=start,
        date_to=end,
    )
    await state.clear()
