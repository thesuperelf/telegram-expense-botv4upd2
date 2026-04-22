from aiogram.fsm.state import State, StatesGroup


class WorkspaceState(StatesGroup):
    waiting_workspace_name = State()
    waiting_workspace_currency = State()
    waiting_join_code = State()
