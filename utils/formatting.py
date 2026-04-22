from datetime import datetime
from decimal import Decimal

from database.models import Workspace, WorkspaceMemberRole, WorkspaceMemberStatus, WorkspaceType


def format_amount(amount: Decimal, currency: str = "RUB") -> str:
    value = f"{amount:,.2f}".replace(",", " ").replace(".", ",")
    currency_label = {
        "RUB": "RUB",
        "USD": "USD",
        "EUR": "EUR",
    }.get(currency.upper(), currency.upper())
    return f"{value} {currency_label}"


def format_dt(dt: datetime) -> str:
    return dt.strftime("%d.%m.%Y %H:%M")


def format_workspace_type(value: WorkspaceType) -> str:
    return {
        WorkspaceType.PERSONAL: "личное",
        WorkspaceType.SHARED: "общее",
    }[value]


def format_member_role(value: WorkspaceMemberRole) -> str:
    return {
        WorkspaceMemberRole.OWNER: "owner",
        WorkspaceMemberRole.ADMIN: "admin",
        WorkspaceMemberRole.MEMBER: "member",
    }[value]


def format_member_status(value: WorkspaceMemberStatus) -> str:
    return {
        WorkspaceMemberStatus.ACTIVE: "активен",
        WorkspaceMemberStatus.INVITED: "приглашен",
        WorkspaceMemberStatus.LEFT: "вышел",
    }[value]


def format_workspace_header(workspace: Workspace) -> str:
    return f"Активное пространство: {workspace.name} ({format_workspace_type(workspace.type)})"


def format_main_menu_text(workspace: Workspace) -> str:
    return f"{format_workspace_header(workspace)}\nВыберите действие в меню ниже."


def format_user_label(telegram_user_id: int, current_telegram_user_id: int | None = None) -> str:
    if current_telegram_user_id is not None and telegram_user_id == current_telegram_user_id:
        return f"Вы ({telegram_user_id})"
    return f"Telegram ID {telegram_user_id}"


def format_member_choice_label(telegram_user_id: int, current_telegram_user_id: int) -> str:
    if telegram_user_id == current_telegram_user_id:
        return "Я"
    return f"ID {telegram_user_id}"
