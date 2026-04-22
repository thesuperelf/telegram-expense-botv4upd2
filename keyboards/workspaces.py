from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, ReplyKeyboardMarkup

from keyboards.common import BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT, make_reply_keyboard


def workspaces_menu_keyboard() -> ReplyKeyboardMarkup:
    return make_reply_keyboard(
        [
            ["Мое активное пространство"],
            ["Мои пространства", "Создать пространство"],
            ["Переключить пространство"],
            ["Пригласить участника", "Вступить по коду"],
            ["Участники пространства", "Удалить участника"],
            [BACK_BUTTON_TEXT],
        ]
    )


def workspace_currency_keyboard() -> ReplyKeyboardMarkup:
    return make_reply_keyboard(
        [
            ["RUB", "USD", "EUR"],
            [BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT],
        ]
    )


def workspace_switch_inline(items: list[tuple[int, str, bool]]) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    for workspace_id, label, is_active in items:
        prefix = "• " if is_active else ""
        keyboard.append(
            [
                InlineKeyboardButton(
                    text=f"{prefix}{label}",
                    callback_data=f"ws:switch:{workspace_id}",
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def workspace_members_inline(removable_items: list[tuple[int, str]]) -> InlineKeyboardMarkup | None:
    if not removable_items:
        return None

    keyboard = [
        [
            InlineKeyboardButton(
                text=f"Удалить {label}",
                callback_data=f"member:remove:{user_id}",
            )
        ]
        for user_id, label in removable_items
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def workspace_confirm_removal_inline(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="Подтвердить удаление",
                    callback_data=f"member:confirm:{user_id}",
                )
            ],
            [InlineKeyboardButton(text="Отмена", callback_data="member:cancel")],
        ]
    )


def workspace_invite_inline() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Обновить код", callback_data="invite:refresh")],
            [InlineKeyboardButton(text="Участники пространства", callback_data="ws:members")],
        ]
    )
