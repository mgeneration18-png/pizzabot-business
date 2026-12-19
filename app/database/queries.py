from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.domain.order_status import can_transition, OrderTransitionError
from app.database import db
from app.database.db import (
    engine, menu, order_items, orders, users, tenant_members, tenant_user_profiles,
    tenant_bot_bindings, tenant_settings, tenants,
)
from app.database.tenant_context import get_tenant_id


def _upsert(table, values, conflict_column, update_values):
    if engine.dialect.name == "postgresql":
        statement = pg_insert(table).values(**values)
    else:
        statement = sqlite_insert(table).values(**values)
    return statement.on_conflict_do_update(
        index_elements=conflict_column if isinstance(conflict_column, (list, tuple)) else [conflict_column],
        set_=update_values(statement.excluded),
    )


async def add_initial_menu():
    tenant_id = get_tenant_id()
    pizzas = [
        ("Маргарита", "Томатный соус, моцарелла, помидоры", 45000, "pizza", "app/assets/pizzas/margarita.jpeg"),
        ("Пепперони", "Томатный соус, моцарелла, пепперони", 55000, "pizza", "app/assets/pizzas/pepperoni.jpeg"),
        ("4 сыра", "Моцарелла, пармезан, дорблю, чеддер", 65000, "pizza", "app/assets/pizzas/four_cheese.jpeg"),
        ("Гавайская", "Курица, ананас, моцарелла", 60000, "pizza", "app/assets/pizzas/hawaiian.jpeg"),
        ("Мясная", "Говядина, курица, пепперони, сыр", 70000, "pizza", "app/assets/pizzas/meat.jpeg"),
    ]
    async with engine.begin() as connection:
        for name, description, price, category, photo_path in pizzas:
            scope = menu.c.tenant_id == tenant_id if db.tenant_schema_ready else True
            existing = await connection.execute(select(menu.c.id).where(scope, menu.c.name == name))
            if existing.first() is None:
                await connection.execute(insert(menu).values(
                    **({"tenant_id": tenant_id} if db.tenant_schema_ready else {}),
                    name=name, description=description, price=price,
                    category=category, photo_path=photo_path,
                ))
            else:
                await connection.execute(
                    update(menu).where(scope, menu.c.name == name, menu.c.photo_path.is_(None))
                    .values(photo_path=photo_path)
                )
    print("Начальное меню добавлено!")


async def get_menu_items():
    async with engine.connect() as connection:
        result = await connection.execute(
            select(menu.c.id, menu.c.name, menu.c.description, menu.c.price, menu.c.photo_path)
            .where((menu.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   menu.c.is_available.is_(True)).order_by(menu.c.id)
        )
        return result.fetchall()


async def get_catalog_items():
    """Return the active catalog fields used by the Mini App API."""
    async with engine.connect() as connection:
        result = await connection.execute(
            select(
                menu.c.id,
                menu.c.name,
                menu.c.description,
                menu.c.price,
                menu.c.category,
                menu.c.photo_path,
            )
            .where((menu.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   menu.c.is_available.is_(True))
            .order_by(menu.c.id)
        )
        return result.fetchall()


async def get_menu_item(menu_id):
    async with engine.connect() as connection:
        result = await connection.execute(
            select(menu.c.name, menu.c.price).where(
                (menu.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                menu.c.id == int(menu_id))
        )
        return result.first()


async def set_user_language(telegram_id, language):
    async with engine.begin() as connection:
        if not db.tenant_schema_ready:
            await connection.execute(_upsert(
                users, {"telegram_id": telegram_id, "language": language}, users.c.telegram_id,
                lambda excluded: {"language": excluded.language},
            ))
            return
        user_result = await connection.execute(select(users.c.id).where(users.c.telegram_id == telegram_id))
        user_id = user_result.scalar_one_or_none()
        if user_id is None:
            user_id = (await connection.execute(insert(users).values(telegram_id=telegram_id).returning(users.c.id))).scalar_one()
        profile = _upsert(
            tenant_user_profiles,
            {"tenant_id": get_tenant_id(), "user_id": user_id, "language": language},
            [tenant_user_profiles.c.tenant_id, tenant_user_profiles.c.user_id],
            lambda excluded: {"language": excluded.language},
        )
        await connection.execute(profile)


async def get_user_language(telegram_id, fallback="ru"):
    async with engine.connect() as connection:
        if not db.tenant_schema_ready:
            result = await connection.execute(select(users.c.language).where(users.c.telegram_id == telegram_id))
            row = result.first()
            return row[0] if row and row[0] in {"ru", "uz"} else fallback
        result = await connection.execute(
            select(tenant_user_profiles.c.language)
            .select_from(tenant_user_profiles.join(users, users.c.id == tenant_user_profiles.c.user_id))
            .where(tenant_user_profiles.c.tenant_id == get_tenant_id(), users.c.telegram_id == telegram_id)
        )
        row = result.first()
        return row[0] if row and row[0] in {"ru", "uz"} else fallback


async def get_user_checkout_details(telegram_id):
    """Return previously shared phone and delivery address, if available."""
    async with engine.connect() as connection:
        if not db.tenant_schema_ready:
            result = await connection.execute(
                select(users.c.phone, users.c.address).where(users.c.telegram_id == telegram_id)
            )
            row = result.first()
            return (row.phone, row.address) if row else (None, None)
        result = await connection.execute(
            select(tenant_user_profiles.c.phone, tenant_user_profiles.c.address)
            .select_from(tenant_user_profiles.join(users, users.c.id == tenant_user_profiles.c.user_id))
            .where(tenant_user_profiles.c.tenant_id == get_tenant_id(), users.c.telegram_id == telegram_id)
        )
        row = result.first()
        return (row.phone, row.address) if row else (None, None)


async def save_order(telegram_id, full_name, phone, address, payment_method, cart, delivery_type="delivery"):
    tenant_id = get_tenant_id()
    async with engine.begin() as connection:
        if not db.tenant_schema_ready:
            user_statement = _upsert(
                users,
                {"telegram_id": telegram_id, "full_name": full_name, "phone": phone, "address": address},
                users.c.telegram_id,
                lambda excluded: {"full_name": excluded.full_name, "phone": excluded.phone, "address": excluded.address},
            ).returning(users.c.id)
            user_id = (await connection.execute(user_statement)).scalar_one()
            items = []
            total_price = 0
            for menu_id, quantity in cart.items():
                quantity = int(quantity)
                if quantity < 1:
                    continue
                price = (await connection.execute(select(menu.c.price).where(
                    menu.c.id == int(menu_id), menu.c.is_available.is_(True)
                ))).scalar_one_or_none()
                if price is None:
                    raise ValueError("Одна из пицц в корзине больше недоступна.")
                items.append((int(menu_id), quantity, price))
                total_price += price * quantity
            if not items:
                raise ValueError("Корзина пуста.")
            order_id = (await connection.execute(insert(orders).values(
                user_id=user_id, total_price=total_price, address=address,
                payment_method=payment_method, delivery_type=delivery_type,
            ).returning(orders.c.id))).scalar_one()
            await connection.execute(insert(order_items), [
                {"order_id": order_id, "menu_id": menu_id, "quantity": quantity, "price": price}
                for menu_id, quantity, price in items
            ])
            return order_id, total_price
        user_result = await connection.execute(select(users.c.id).where(users.c.telegram_id == telegram_id))
        user_id = user_result.scalar_one_or_none()
        if user_id is None:
            user_id = (await connection.execute(insert(users).values(telegram_id=telegram_id).returning(users.c.id))).scalar_one()
        if user_id is None:
            raise ValueError("Не удалось сохранить данные клиента.")

        await connection.execute(_upsert(
            tenant_user_profiles,
            {"tenant_id": tenant_id, "user_id": user_id, "full_name": full_name,
             "phone": phone, "address": address},
            [tenant_user_profiles.c.tenant_id, tenant_user_profiles.c.user_id],
            lambda excluded: {"full_name": excluded.full_name, "phone": excluded.phone,
                              "address": excluded.address},
        ))

        items = []
        total_price = 0
        for menu_id, quantity in cart.items():
            quantity = int(quantity)
            if quantity < 1:
                continue
            result = await connection.execute(
                select(menu.c.price).where(menu.c.tenant_id == tenant_id, menu.c.id == int(menu_id), menu.c.is_available.is_(True))
            )
            price = result.scalar_one_or_none()
            if price is None:
                raise ValueError("Одна из пицц в корзине больше недоступна.")
            items.append((int(menu_id), quantity, price))
            total_price += price * quantity
        if not items:
            raise ValueError("Корзина пуста.")

        order_id = (await connection.execute(
            insert(orders).values(
                tenant_id=tenant_id, user_id=user_id,
                total_price=total_price,
                address=address,
                payment_method=payment_method,
                delivery_type=delivery_type,
            ).returning(orders.c.id)
        )).scalar_one()

        await connection.execute(
            insert(order_items),
            [
                {"tenant_id": tenant_id, "order_id": order_id, "menu_id": menu_id, "quantity": quantity, "price": price}
                for menu_id, quantity, price in items
            ],
        )
        return order_id, total_price


async def get_user_orders(telegram_id, limit=10):
    async with engine.connect() as connection:
        result = await connection.execute(
            select(orders.c.id, orders.c.total_price, orders.c.payment_method,
                   orders.c.status, orders.c.created_at)
            .select_from(orders.join(users, users.c.id == orders.c.user_id))
            .where((orders.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   users.c.telegram_id == telegram_id)
            .order_by(orders.c.created_at.desc(), orders.c.id.desc())
            .limit(limit)
        )
        rows = result.fetchall()
        output = []
        for order in rows:
            item_result = await connection.execute(
                select(menu.c.name, order_items.c.quantity, order_items.c.price)
                .select_from(order_items.join(menu, menu.c.id == order_items.c.menu_id))
                .where((order_items.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                       order_items.c.order_id == order[0])
                .order_by(order_items.c.id)
            )
            output.append((*order, item_result.fetchall()))
        return output


async def get_order_items(order_id):
    async with engine.connect() as connection:
        result = await connection.execute(
            select(menu.c.name, order_items.c.quantity, order_items.c.price)
            .select_from(order_items.join(menu, menu.c.id == order_items.c.menu_id))
            .where((order_items.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   order_items.c.order_id == order_id)
            .order_by(order_items.c.id)
        )
        return result.fetchall()


async def get_order_for_user(telegram_id, order_id):
    """Return an order only when it belongs to the requesting Telegram user."""
    async with engine.connect() as connection:
        result = await connection.execute(
            select(
                orders.c.id,
                orders.c.total_price,
                orders.c.status,
                orders.c.delivery_type,
                orders.c.created_at,
            )
            .select_from(orders.join(users, users.c.id == orders.c.user_id))
            .where((orders.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   orders.c.id == order_id, users.c.telegram_id == telegram_id)
        )
        return result.first()


async def set_order_status(order_id, expected_status, new_status):
    if not can_transition(expected_status, new_status):
        return False
    async with engine.begin() as connection:
        result = await connection.execute(
            update(orders)
            .where((orders.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                   orders.c.id == order_id, orders.c.status == expected_status)
            .values(status=new_status)
        )
        return result.rowcount == 1


async def has_tenant_role(telegram_user_id, allowed_roles):
    if not db.tenant_schema_ready:
        from app.config import ADMIN_ID
        return bool(ADMIN_ID and telegram_user_id == ADMIN_ID)
    async with engine.connect() as connection:
        result = await connection.execute(
            select(tenant_members.c.id).where(
                tenant_members.c.tenant_id == get_tenant_id(),
                tenant_members.c.telegram_user_id == telegram_user_id,
                tenant_members.c.is_active.is_(True),
                tenant_members.c.role.in_(tuple(allowed_roles)),
            )
        )
        return result.first() is not None


async def get_tenant_orders(limit=100, offset=0):
    if not db.tenant_schema_ready:
        async with engine.connect() as connection:
            result = await connection.execute(
                select(orders.c.id, orders.c.total_price, orders.c.status, orders.c.delivery_type,
                       orders.c.address, orders.c.payment_method, orders.c.created_at,
                       users.c.telegram_id, users.c.full_name, users.c.phone)
                .select_from(orders.join(users, users.c.id == orders.c.user_id))
                .order_by(orders.c.created_at.desc(), orders.c.id.desc())
                .limit(limit)
                .offset(offset)
            )
            return result.fetchall()
    tenant_id = get_tenant_id()
    async with engine.connect() as connection:
        result = await connection.execute(
            select(orders.c.id, orders.c.total_price, orders.c.status, orders.c.delivery_type,
                   orders.c.address, orders.c.payment_method, orders.c.created_at,
                   users.c.telegram_id, tenant_user_profiles.c.full_name, tenant_user_profiles.c.phone)
            .select_from(orders.join(users, users.c.id == orders.c.user_id).join(
                tenant_user_profiles,
                (tenant_user_profiles.c.user_id == users.c.id)
                & (tenant_user_profiles.c.tenant_id == orders.c.tenant_id),
            ))
            .where(orders.c.tenant_id == tenant_id)
            .order_by(orders.c.created_at.desc(), orders.c.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return result.fetchall()


async def get_tenant_order_items(order_ids):
    """Load the line items for one page of orders."""
    if not order_ids:
        return []
    statement = (
        select(order_items.c.order_id, menu.c.name, order_items.c.quantity, order_items.c.price)
        .select_from(order_items.join(menu, menu.c.id == order_items.c.menu_id))
        .where(order_items.c.order_id.in_(order_ids))
        .order_by(order_items.c.order_id, order_items.c.id)
    )
    if db.tenant_schema_ready:
        tenant_id = get_tenant_id()
        statement = statement.where(order_items.c.tenant_id == tenant_id, menu.c.tenant_id == tenant_id)
    async with engine.connect() as connection:
        return (await connection.execute(statement)).fetchall()


async def set_tenant_order_status(order_id, new_status):
    scope = [orders.c.id == int(order_id)]
    if db.tenant_schema_ready:
        scope.append(orders.c.tenant_id == get_tenant_id())
    async with engine.begin() as connection:
        current = (await connection.execute(select(orders.c.status).where(*scope))).scalar_one_or_none()
        if current is None:
            return False
        if not can_transition(current, new_status):
            raise OrderTransitionError(f"Переход из «{current}» в «{new_status}» невозможен.")
        if current == new_status:
            return True
        result = await connection.execute(
            update(orders).where(*scope, orders.c.status == current).values(status=new_status)
        )
        if result.rowcount != 1:
            raise OrderTransitionError("Статус уже изменён. Обновите заказ.")
        return True


async def delete_customer_personal_data(telegram_id):
    """Erase tenant profile details and addresses while retaining accounting rows."""
    async with engine.begin() as connection:
        if not db.tenant_schema_ready:
            raise RuntimeError("Personal data deletion endpoint requires the tenant schema migration")
        user_result = await connection.execute(select(users.c.id).where(users.c.telegram_id == telegram_id))
        user_id = user_result.scalar_one_or_none()
        if user_id is None:
            return False
        tenant_id = get_tenant_id()
        await connection.execute(
            update(tenant_user_profiles).where(
                tenant_user_profiles.c.tenant_id == tenant_id,
                tenant_user_profiles.c.user_id == user_id,
            ).values(full_name=None, phone=None, address=None)
        )
        await connection.execute(
            update(orders).where(orders.c.tenant_id == tenant_id, orders.c.user_id == user_id)
            .values(address=None)
        )
        return True


async def get_tenant_bot_binding(slug):
    """Resolve a restaurant by public slug without returning its token."""
    if not db.tenant_schema_ready:
        if slug == "pizzabot":
            return {"tenant_id": 1, "status": "active", "token_secret_ref": "env:BOT_TOKEN"}
        return None
    async with engine.connect() as connection:
        result = await connection.execute(
            select(tenants.c.id, tenants.c.status, tenant_bot_bindings.c.token_secret_ref)
            .select_from(tenants.join(tenant_bot_bindings, tenants.c.id == tenant_bot_bindings.c.tenant_id))
            .where(tenants.c.slug == slug, tenant_bot_bindings.c.is_active.is_(True))
        )
        row = result.first()
        if row is None:
            return None
        return {"tenant_id": row.id, "status": row.status, "token_secret_ref": row.token_secret_ref}


async def get_tenant_manager_chat_id():
    if not db.tenant_schema_ready:
        from app.config import MANAGER_CHAT_ID
        return MANAGER_CHAT_ID
    async with engine.connect() as connection:
        result = await connection.execute(
            select(tenant_settings.c.manager_chat_id).where(
                tenant_settings.c.tenant_id == get_tenant_id()
            )
        )
        return result.scalar_one_or_none()


async def get_admin_catalog():
    async with engine.connect() as connection:
        result = await connection.execute(
            select(menu.c.id, menu.c.name, menu.c.description, menu.c.price,
                   menu.c.category, menu.c.photo_path, menu.c.is_available)
            .where((menu.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True)
            .order_by(menu.c.category, menu.c.id)
        )
        return result.fetchall()


async def create_catalog_item(*, name, description, price, category, photo_path):
    values = {
        "name": name, "description": description, "price": price,
        "category": category, "photo_path": photo_path, "is_available": True,
    }
    if db.tenant_schema_ready:
        values["tenant_id"] = get_tenant_id()
    async with engine.begin() as connection:
        result = await connection.execute(insert(menu).values(**values).returning(menu.c.id))
        return result.scalar_one()


async def update_catalog_item(item_id, changes):
    if not changes:
        return False
    async with engine.begin() as connection:
        result = await connection.execute(
            update(menu).where(
                (menu.c.tenant_id == get_tenant_id()) if db.tenant_schema_ready else True,
                menu.c.id == int(item_id),
            ).values(**changes)
        )
        return result.rowcount == 1
