from aiogram.fsm.state import State, StatesGroup

class OrderStates(StatesGroup):
    waiting_for_delivery_type = State()
    waiting_for_contact = State()
    waiting_for_location = State()
    waiting_for_payment = State()
