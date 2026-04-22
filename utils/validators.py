import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

MAX_EXPENSE_AMOUNT = Decimal("9999999999.99")
DEFAULT_WORKSPACE_CURRENCY = "RUB"


def normalize_name(value: str) -> str:
    return " ".join((value or "").strip().split())


def make_normalized_name(value: str) -> str:
    return normalize_name(value).casefold()


def normalize_invite_code(value: str) -> str:
    return normalize_name(value).replace(" ", "").upper()


def validate_workspace_name(value: str) -> str:
    name = normalize_name(value)
    if len(name) < 2:
        raise ValueError("Название должно содержать минимум 2 символа.")
    if len(name) > 100:
        raise ValueError("Название должно содержать максимум 100 символов.")
    return name


def validate_category_name(value: str) -> str:
    name = normalize_name(value)
    if len(name) < 2:
        raise ValueError("Название категории должно содержать минимум 2 символа.")
    if len(name) > 100:
        raise ValueError("Название категории должно содержать максимум 100 символов.")
    return name


def parse_currency(value: str) -> str:
    currency = normalize_name(value).upper()
    if len(currency) < 3 or len(currency) > 10 or not currency.isalpha():
        raise ValueError("Укажите валюту буквами, например: RUB, USD или EUR.")
    return currency


def parse_amount(value: str) -> Decimal:
    raw_value = (value or "").strip()
    if not raw_value:
        raise ValueError("Введите сумму. Например: 450 или 450.75")

    normalized = raw_value.replace(" ", "").replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d{1,2})?", normalized):
        raise ValueError(
            "Сумма должна содержать только цифры и до 2 знаков после запятой. Пример: 450.75"
        )

    try:
        amount = Decimal(normalized)
    except InvalidOperation as exc:
        raise ValueError(
            "Не удалось распознать сумму. Используйте только цифры и разделитель '.' или ','."
        ) from exc

    if amount <= 0:
        raise ValueError("Сумма должна быть больше нуля.")

    amount = amount.quantize(Decimal("0.01"))
    if amount > MAX_EXPENSE_AMOUNT:
        raise ValueError("Сумма слишком большая для сохранения.")

    return amount


def parse_date(value: str) -> date | None:
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None
