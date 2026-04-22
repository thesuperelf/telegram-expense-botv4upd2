import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from database.models import WorkspaceMemberRole, WorkspaceMemberStatus, WorkspaceType
from handlers.support import (
    require_callback_context,
    require_message_context,
    send_main_menu,
    send_workspaces_menu,
)
from keyboards.common import navigation_keyboard
from keyboards.workspaces import (
    workspace_confirm_removal_inline,
    workspace_currency_keyboard,
    workspace_invite_inline,
    workspace_members_inline,
    workspace_switch_inline,
    workspaces_menu_keyboard,
)
from services.invite_service import (
    InviteAlreadyMemberError,
    InviteAlreadyUsedError,
    InviteExpiredError,
    InviteNotFoundError,
    accept_invite,
    create_workspace_invite,
)
from services.membership_service import (
    WorkspaceLastOwnerRemovalError,
    WorkspaceOwnerRemovalByAdminError,
    WorkspacePermissionError,
    WorkspaceSelfRemovalError,
    count_active_members,
    count_active_owners,
    ensure_can_invite_members,
    ensure_can_manage_members,
    ensure_can_remove_member,
    get_workspace_member,
    list_workspace_members,
    remove_member,
)
from services.user_service import bootstrap_user_context
from services.workspace_service import create_workspace, list_user_workspaces, set_active_workspace
from states.workspace_states import WorkspaceState
from utils.formatting import (
    format_member_role,
    format_member_status,
    format_user_label,
    format_workspace_header,
    format_workspace_type,
)
from utils.validators import parse_currency, validate_workspace_name

router = Router()
logger = logging.getLogger(__name__)


def _build_members_text(context, members, *, note: str | None = None) -> tuple[str, list[tuple[int, str]]]:
    lines: list[str] = []
    if note:
        lines.append(note)
    lines.append(format_workspace_header(context.active_workspace))
    lines.append("Участники пространства:")

    removable_items: list[tuple[int, str]] = []
    for member in members:
        user_label = format_user_label(member.user.telegram_user_id, context.user.telegram_user_id)
        owner_mark = " [owner]" if member.role == WorkspaceMemberRole.OWNER else ""
        lines.append(
            f"• {user_label} — роль: {format_member_role(member.role)}{owner_mark}, "
            f"статус: {format_member_status(member.status)}"
        )
        if context.active_membership.role == WorkspaceMemberRole.OWNER and member.user_id != context.user.id:
            removable_items.append((member.user_id, str(member.user.telegram_user_id)))

    if context.active_membership.role == WorkspaceMemberRole.OWNER and removable_items:
        lines.extend(
            [
                "",
                "Для удаления участника используйте кнопки ниже.",
            ]
        )

    return "\n".join(lines), removable_items


async def _render_members_message(message: Message, session: AsyncSession, context, *, note: str | None = None) -> None:
    members = await list_workspace_members(session, context.active_workspace.id)
    text, removable_items = _build_members_text(context, members, note=note)
    await message.answer(text, reply_markup=workspaces_menu_keyboard())
    inline_markup = workspace_members_inline(removable_items)
    if inline_markup is not None:
        await message.answer("Управление участниками:", reply_markup=inline_markup)


async def _render_members_callback(callback: CallbackQuery, session: AsyncSession, context, *, note: str | None = None) -> None:
    if callback.message is None:
        await callback.answer()
        return

    members = await list_workspace_members(session, context.active_workspace.id)
    text, removable_items = _build_members_text(context, members, note=note)
    await callback.message.edit_text(text, reply_markup=workspace_members_inline(removable_items))
    await callback.answer()


def _build_workspace_switch_items(context, memberships) -> list[tuple[int, str, bool]]:
    items: list[tuple[int, str, bool]] = []
    for membership in memberships:
        workspace = membership.workspace
        label = f"{workspace.name} ({format_workspace_type(workspace.type)}, {format_member_role(membership.role)})"
        items.append((workspace.id, label, workspace.id == context.active_workspace.id))
    return items


async def _process_join_code(
    message: Message,
    session: AsyncSession,
    *,
    raw_code: str,
    retry_markup,
) -> bool:
    context = await bootstrap_user_context(session, message.from_user.id)
    code = raw_code.strip()
    if not code:
        if context.changed:
            await session.commit()
        await message.answer("Введите код приглашения.", reply_markup=retry_markup)
        return False

    try:
        workspace = await accept_invite(session, code=code, user_id=context.user.id)
    except InviteNotFoundError:
        if context.changed:
            await session.commit()
        await message.answer("Код приглашения не найден.", reply_markup=retry_markup)
        return False
    except InviteAlreadyUsedError:
        if context.changed:
            await session.commit()
        await message.answer("Этот код уже был использован.", reply_markup=retry_markup)
        return False
    except InviteExpiredError:
        if context.changed:
            await session.commit()
        await message.answer("Код приглашения больше не действует.", reply_markup=retry_markup)
        return False
    except InviteAlreadyMemberError as exc:
        workspace = exc.workspace

    await set_active_workspace(session, user=context.user, workspace_id=workspace.id)
    await session.commit()

    refreshed_context = await require_message_context(message, session)
    if refreshed_context is not None:
        await send_main_menu(
            message,
            refreshed_context,
            note=f"Вы вошли в пространство «{workspace.name}». Оно стало активным.",
        )
    return True


@router.message(F.text == "Пространства")
async def workspaces_menu(message: Message, state: FSMContext, session: AsyncSession) -> None:
    await state.clear()
    context = await require_message_context(message, session)
    if context is None:
        return
    await send_workspaces_menu(message, context)


@router.message(F.text == "Мое активное пространство")
async def show_active_workspace(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    members_count = await count_active_members(session, context.active_workspace.id)
    text = (
        f"{format_workspace_header(context.active_workspace)}\n"
        f"Тип: {format_workspace_type(context.active_workspace.type)}\n"
        f"Валюта: {context.active_workspace.default_currency}\n"
        f"Ваша роль: {format_member_role(context.active_membership.role)}\n"
        f"Участников: {members_count}"
    )
    await message.answer(text, reply_markup=workspaces_menu_keyboard())


@router.message(F.text == "Мои пространства")
async def list_my_workspaces(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    memberships = await list_user_workspaces(session, context.user.id)
    lines = [format_workspace_header(context.active_workspace), "Ваши пространства:"]
    for membership in memberships:
        workspace = membership.workspace
        active_mark = " [активно]" if workspace.id == context.active_workspace.id else ""
        lines.append(
            f"• {workspace.name} ({format_workspace_type(workspace.type)}) — "
            f"роль: {format_member_role(membership.role)}{active_mark}"
        )

    await message.answer("\n".join(lines), reply_markup=workspaces_menu_keyboard())


@router.message(F.text == "Создать пространство")
async def create_workspace_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    await state.clear()
    await state.set_state(WorkspaceState.waiting_workspace_name)
    await message.answer(
        "Введите название нового общего пространства:",
        reply_markup=navigation_keyboard(),
    )


@router.message(WorkspaceState.waiting_workspace_name)
async def create_workspace_name(message: Message, state: FSMContext) -> None:
    try:
        workspace_name = validate_workspace_name(message.text or "")
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=navigation_keyboard())
        return

    await state.update_data(workspace_name=workspace_name)
    await state.set_state(WorkspaceState.waiting_workspace_currency)
    await message.answer(
        "Укажите валюту нового пространства. Например: RUB, USD или EUR.",
        reply_markup=workspace_currency_keyboard(),
    )


@router.message(WorkspaceState.waiting_workspace_currency)
async def create_workspace_finish(message: Message, state: FSMContext, session: AsyncSession) -> None:
    data = await state.get_data()
    workspace_name = data.get("workspace_name")
    if not workspace_name:
        await state.clear()
        context = await require_message_context(message, session)
        if context is not None:
            await send_workspaces_menu(message, context, note="Сценарий создания пространства был сброшен.")
        return

    try:
        currency = parse_currency(message.text or "")
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=workspace_currency_keyboard())
        return

    context = await require_message_context(message, session)
    if context is None:
        return

    workspace = await create_workspace(
        session,
        owner_user_id=context.user.id,
        name=workspace_name,
        workspace_type=WorkspaceType.SHARED,
        default_currency=currency,
    )
    await set_active_workspace(session, user=context.user, workspace_id=workspace.id)
    await session.commit()
    await state.clear()

    refreshed_context = await require_message_context(message, session)
    if refreshed_context is not None:
        logger.info("Workspace created: user_id=%s workspace_id=%s", message.from_user.id, workspace.id)
        await send_main_menu(
            message,
            refreshed_context,
            note=f"Пространство «{workspace.name}» создано и стало активным.",
        )


@router.message(F.text == "Переключить пространство")
async def switch_workspace_start(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    memberships = await list_user_workspaces(session, context.user.id)
    if len(memberships) <= 1:
        await send_workspaces_menu(
            message,
            context,
            note="У вас пока только одно доступное пространство. Переключать нечего.",
        )
        return

    await message.answer(
        "Выберите пространство для переключения:",
        reply_markup=workspace_switch_inline(_build_workspace_switch_items(context, memberships)),
    )


@router.callback_query(lambda callback: (callback.data or "").startswith("ws:switch:"))
async def switch_workspace_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return

    workspace_id = int((callback.data or "").split(":")[-1])
    workspace = await set_active_workspace(session, user=context.user, workspace_id=workspace_id)
    await session.commit()
    await callback.answer("Активное пространство переключено.")

    if callback.message is not None:
        await callback.message.edit_text(
            f"Активное пространство переключено на «{workspace.name}».",
            reply_markup=None,
        )
        refreshed_context = await require_callback_context(callback, session)
        if refreshed_context is not None:
            await callback.message.answer(
                f"{format_workspace_header(refreshed_context.active_workspace)}\nВыберите действие в меню ниже.",
                reply_markup=workspaces_menu_keyboard(),
            )


@router.message(F.text == "Пригласить участника")
async def invite_member(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    if context.active_workspace.type == WorkspaceType.PERSONAL:
        await send_workspaces_menu(
            message,
            context,
            note="В личное пространство нельзя приглашать участников. Создайте общее пространство.",
        )
        return

    try:
        ensure_can_invite_members(context.active_membership)
    except WorkspacePermissionError:
        await send_workspaces_menu(
            message,
            context,
            note="Приглашать участников могут только owner и admin активного пространства.",
        )
        return

    invite = await create_workspace_invite(
        session,
        workspace_id=context.active_workspace.id,
        created_by_user_id=context.user.id,
    )
    await session.commit()

    await message.answer(
        (
            f"{format_workspace_header(context.active_workspace)}\n"
            f"Код приглашения: {invite.code}\n"
            "Другой пользователь может отправить команду:\n"
            f"/join {invite.code}\n"
            "или открыть раздел «Пространства» -> «Вступить по коду»."
        ),
        reply_markup=workspace_invite_inline(),
    )


@router.callback_query(lambda callback: callback.data == "invite:refresh")
async def invite_refresh_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return

    if context.active_workspace.type == WorkspaceType.PERSONAL:
        await callback.answer("Для личного пространства приглашения недоступны.", show_alert=True)
        return

    try:
        ensure_can_invite_members(context.active_membership)
    except WorkspacePermissionError:
        await callback.answer("Недостаточно прав для создания приглашения.", show_alert=True)
        return

    invite = await create_workspace_invite(
        session,
        workspace_id=context.active_workspace.id,
        created_by_user_id=context.user.id,
    )
    await session.commit()

    if callback.message is not None:
        await callback.message.edit_text(
            (
                f"{format_workspace_header(context.active_workspace)}\n"
                f"Новый код приглашения: {invite.code}\n"
                f"Команда для входа: /join {invite.code}"
            ),
            reply_markup=workspace_invite_inline(),
        )
    await callback.answer("Код приглашения обновлен.")


@router.message(Command("join"))
async def join_by_command(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    session: AsyncSession,
) -> None:
    await state.clear()
    if not command.args:
        await state.set_state(WorkspaceState.waiting_join_code)
        await message.answer(
            "Введите код приглашения в пространство:",
            reply_markup=navigation_keyboard(),
        )
        return

    await _process_join_code(
        message,
        session,
        raw_code=command.args,
        retry_markup=workspaces_menu_keyboard(),
    )


@router.message(F.text == "Вступить по коду")
async def join_workspace_start(message: Message, state: FSMContext, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return

    await state.clear()
    await state.set_state(WorkspaceState.waiting_join_code)
    await message.answer(
        "Введите код приглашения в пространство:",
        reply_markup=navigation_keyboard(),
    )


@router.message(WorkspaceState.waiting_join_code)
async def join_workspace_finish(message: Message, state: FSMContext, session: AsyncSession) -> None:
    joined = await _process_join_code(
        message,
        session,
        raw_code=message.text or "",
        retry_markup=navigation_keyboard(),
    )
    if joined:
        await state.clear()


@router.message(F.text == "Участники пространства")
@router.message(F.text == "Удалить участника")
async def workspace_members_list(message: Message, session: AsyncSession) -> None:
    context = await require_message_context(message, session)
    if context is None:
        return
    await _render_members_message(message, session, context)


@router.callback_query(lambda callback: callback.data == "ws:members")
async def workspace_members_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return
    await _render_members_callback(callback, session, context)


@router.callback_query(lambda callback: (callback.data or "").startswith("member:remove:"))
async def remove_member_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return

    try:
        ensure_can_manage_members(context.active_membership)
    except WorkspacePermissionError:
        await callback.answer("Только owner может управлять участниками.", show_alert=True)
        return

    target_user_id = int((callback.data or "").split(":")[-1])
    target_member = await get_workspace_member(session, context.active_workspace.id, target_user_id)
    if target_member is None or target_member.status != WorkspaceMemberStatus.ACTIVE:
        await callback.answer("Участник уже недоступен.", show_alert=True)
        return

    owner_count = await count_active_owners(session, context.active_workspace.id)
    try:
        ensure_can_remove_member(
            context.active_membership,
            target_member,
            active_owner_count=owner_count,
        )
    except WorkspaceSelfRemovalError:
        await callback.answer("Нельзя удалить самого себя.", show_alert=True)
        return
    except WorkspaceOwnerRemovalByAdminError:
        await callback.answer("Admin не может удалить owner.", show_alert=True)
        return
    except WorkspaceLastOwnerRemovalError:
        await callback.answer("Нельзя удалить последнего owner.", show_alert=True)
        return
    except WorkspacePermissionError:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    if callback.message is not None:
        await callback.message.edit_text(
            (
                f"Подтвердите удаление участника {target_member.user.telegram_user_id}.\n"
                f"Роль: {format_member_role(target_member.role)}"
            ),
            reply_markup=workspace_confirm_removal_inline(target_user_id),
        )
    await callback.answer()


@router.callback_query(lambda callback: (callback.data or "").startswith("member:confirm:"))
async def confirm_remove_member_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return

    try:
        ensure_can_manage_members(context.active_membership)
    except WorkspacePermissionError:
        await callback.answer("Только owner может управлять участниками.", show_alert=True)
        return

    target_user_id = int((callback.data or "").split(":")[-1])
    target_member = await get_workspace_member(session, context.active_workspace.id, target_user_id)
    if target_member is None or target_member.status != WorkspaceMemberStatus.ACTIVE:
        await callback.answer("Участник уже недоступен.", show_alert=True)
        return

    owner_count = await count_active_owners(session, context.active_workspace.id)
    try:
        ensure_can_remove_member(
            context.active_membership,
            target_member,
            active_owner_count=owner_count,
        )
    except WorkspaceSelfRemovalError:
        await callback.answer("Нельзя удалить самого себя.", show_alert=True)
        return
    except WorkspaceOwnerRemovalByAdminError:
        await callback.answer("Admin не может удалить owner.", show_alert=True)
        return
    except WorkspaceLastOwnerRemovalError:
        await callback.answer("Нельзя удалить последнего owner.", show_alert=True)
        return
    except WorkspacePermissionError:
        await callback.answer("Недостаточно прав.", show_alert=True)
        return

    removed = await remove_member(session, context.active_workspace.id, target_user_id)
    if not removed:
        await callback.answer("Не удалось удалить участника.", show_alert=True)
        return

    await session.commit()
    logger.info(
        "Workspace member removed: workspace_id=%s actor_user_id=%s target_user_id=%s",
        context.active_workspace.id,
        context.user.id,
        target_user_id,
    )

    refreshed_context = await require_callback_context(callback, session)
    if refreshed_context is not None:
        await _render_members_callback(
            callback,
            session,
            refreshed_context,
            note=f"Участник {target_member.user.telegram_user_id} удален.",
        )


@router.callback_query(lambda callback: callback.data == "member:cancel")
async def cancel_remove_member_callback(callback: CallbackQuery, session: AsyncSession) -> None:
    context = await require_callback_context(callback, session)
    if context is None:
        return
    await _render_members_callback(callback, session, context)
