from aiogram.fsm.state import State, StatesGroup


class StatsRangeState(StatesGroup):
    waiting_filter = State()
    waiting_member = State()
    waiting_period = State()
    waiting_start_date = State()
    waiting_end_date = State()
