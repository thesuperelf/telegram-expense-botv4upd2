from aiogram.types import ReplyKeyboardMarkup

from keyboards.common import BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT, make_reply_keyboard


def stats_filter_keyboard() -> ReplyKeyboardMarkup:
    return make_reply_keyboard(
        [
            ["Все участники", "Только мои расходы"],
            ["Выбрать участника"],
            [BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT],
        ]
    )


def stats_member_keyboard(labels: list[str]) -> ReplyKeyboardMarkup:
    rows = [[label] for label in labels]
    rows.append([BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT])
    return make_reply_keyboard(rows)


def stats_period_keyboard() -> ReplyKeyboardMarkup:
    return make_reply_keyboard(
        [
            ["Сегодня", "7 дней"],
            ["30 дней", "Этот месяц"],
            ["Произвольный диапазон"],
            [BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT],
        ]
    )
