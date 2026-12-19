from aiogram.fsm.state import State, StatesGroup


class CartStates(StatesGroup):
    choosing_quantity = State()