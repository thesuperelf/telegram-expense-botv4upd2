import logging

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from handlers.support import require_message_context, send_categories_menu, user_can_manage_categories
from keyboards.categories import categories_menu_keyboard
from keyboards.common import navigation_keyboard
from services.category_service import (
    CategoryAlreadyExistsError,
    CategoryInUseError,
    CategoryNotFoundError,
    create_category,
    delete_category,
    list_categories,
)
from services.membership_service import WorkspacePermissionError, ensure_can_manage_categories
from states.category_states import CategoryState
from utils.formatting import format_workspace_header
from utils.validators import validate_category_name

router = Router()
logger = logging.getLogger(__name__)


@router.message(F.text == "Категории")
async def categories_menu(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    context = await require_message_context(message, session)
    if context is None:
        return
    await send_categories_menu(message, context)


@router.message(F.text == "Список категорий")
async def list_all_categories(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    categories = await list_categories(session, context.active_workspace.id)
    lines = [format_workspace_header(context.active_workspace), "Категории пространства:"]
    for category in categories:
        default_mark = " [default]" if category.is_default else ""
        lines.append(f"• {category.name}{default_mark}")

    await message.answer(
        "\n".join(lines),
        reply_markup=categories_menu_keyboard(can_manage=user_can_manage_categories(context)),
    )


@router.message(F.text == "Добавить категорию")
async def add_category_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    try:
        ensure_can_manage_categories(context.active_membership)
    except WorkspacePermissionError:
        await send_categories_menu(
            message,
            context,
            note="Добавлять категории могут только owner и admin активного пространства.",
        )
        return

    await state.clear()
    await state.set_state(CategoryState.waiting_new_category_name)
    await message.answer(
        "Введите название новой категории:",
        reply_markup=navigation_keyboard(),
    )


@router.message(CategoryState.waiting_new_category_name)
async def add_category_finish(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    try:
        ensure_can_manage_categories(context.active_membership)
        category_name = validate_category_name(message.text or "")
        category = await create_category(session, context.active_workspace.id, category_name)
    except WorkspacePermissionError:
        await state.clear()
        await send_categories_menu(
            message,
            context,
            note="Добавлять категории могут только owner и admin активного пространства.",
        )
        return
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=navigation_keyboard())
        return
    except CategoryAlreadyExistsError as exc:
        await message.answer(
            f"Категория «{exc.args[0]}» уже существует в этом пространстве.",
            reply_markup=navigation_keyboard(),
        )
        return

    await session.commit()
    await state.clear()
    logger.info(
        "Category created: workspace_id=%s name=%s user_id=%s",
        context.active_workspace.id,
        category.name,
        message.from_user.id,
    )

    refreshed_context = await require_message_context(message, session)
    if refreshed_context is not None:
        await send_categories_menu(
            message,
            refreshed_context,
            note=f"Категория «{category.name}» добавлена.",
        )


@router.message(F.text == "Удалить категорию")
async def delete_category_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    try:
        ensure_can_manage_categories(context.active_membership)
    except WorkspacePermissionError:
        await send_categories_menu(
            message,
            context,
            note="Удалять категории могут только owner и admin активного пространства.",
        )
        return

    await state.clear()
    await state.set_state(CategoryState.waiting_delete_category_name)
    await message.answer(
        "Введите название категории для удаления:",
        reply_markup=navigation_keyboard(),
    )


@router.message(CategoryState.waiting_delete_category_name)
async def delete_category_finish(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    try:
        ensure_can_manage_categories(context.active_membership)
        category_name = validate_category_name(message.text or "")
        category = await delete_category(session, context.active_workspace.id, category_name)
    except WorkspacePermissionError:
        await state.clear()
        await send_categories_menu(
            message,
            context,
            note="Удалять категории могут только owner и admin активного пространства.",
        )
        return
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=navigation_keyboard())
        return
    except CategoryNotFoundError:
        await message.answer("Категория не найдена.", reply_markup=navigation_keyboard())
        return
    except CategoryInUseError as exc:
        await message.answer(
            f"Категория «{exc.args[0]}» уже используется в расходах и не может быть удалена.",
            reply_markup=navigation_keyboard(),
        )
        return

    await session.commit()
    await state.clear()
    logger.info(
        "Category deleted: workspace_id=%s name=%s user_id=%s",
        context.active_workspace.id,
        category.name,
        message.from_user.id,
    )

    refreshed_context = await require_message_context(message, session)
    if refreshed_context is not None:
        await send_categories_menu(
            message,
            refreshed_context,
            note=f"Категория «{category.name}» удалена.",
        )
