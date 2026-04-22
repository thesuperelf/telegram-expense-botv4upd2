from aiogram.types import ReplyKeyboardMarkup

from keyboards.common import BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT, make_reply_keyboard


def paid_by_keyboard(labels: list[str]) -> ReplyKeyboardMarkup:
    rows: list[list[str]] = []
    current_row: list[str] = []

    for label in labels:
        current_row.append(label)
        if len(current_row) == 2:
            rows.append(current_row)
            current_row = []

    if current_row:
        rows.append(current_row)

    rows.append([BACK_BUTTON_TEXT, CANCEL_BUTTON_TEXT])
    return make_reply_keyboard(rows)
