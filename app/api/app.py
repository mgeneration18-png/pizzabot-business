from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
import asyncio
import hashlib
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from aiogram import Bot
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from app.api.auth import InitDataError, validate_init_data
from app.config import ADMIN_APP_URL, BOT_TOKEN, MINI_APP_URL
from app.domain.order_status import is_order_status, OrderTransitionError
from app.database.reports import sales_report
from app.database.queries import (
    get_catalog_items,
    get_admin_catalog,
    create_catalog_item,
    update_catalog_item,
    delete_customer_personal_data,
    get_order_for_user,
    get_tenant_orders,
    get_tenant_order_items,
    get_user_checkout_details,
    has_tenant_role,
    get_tenant_bot_binding,
    get_tenant_manager_chat_id,
    save_order,
    set_tenant_order_status,
)
from app.database import db
from app.database.db import detect_tenant_schema
from app.database.tenant_context import reset_tenant_id, set_tenant_id
from app.tenancy.credentials import BotCredentialError, resolve_bot_token
from app.handlers.manager import send_order_to_manager


class Coordinates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class CheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cart: dict[str, StrictInt]
    delivery_type: Literal["delivery", "pickup"]
    payment_method: Literal["cash", "card"]
    phone: str | None = Field(default=None, min_length=3, max_length=40)
    location: Coordinates | None = None


class AdminMenuCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price: StrictInt = Field(gt=0, le=100_000_000)
    category: str = Field(min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")
    photo: str | None = Field(default=None, max_length=100)


class AdminMenuPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price: StrictInt | None = Field(default=None, gt=0, le=100_000_000)
    category: str | None = Field(default=None, min_length=1, max_length=40, pattern=r"^[a-zA-Z0-9_-]+$")
    photo: str | None = Field(default=None, max_length=100)
    is_available: bool | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await detect_tenant_schema()
    yield


app = FastAPI(title="PizzaBot Mini App API", version="1.0", lifespan=lifespan)
allowed_origins = []
for configured_app_url in (MINI_APP_URL, ADMIN_APP_URL):
    configured_origin = urlsplit(configured_app_url)
    origin = f"{configured_origin.scheme}://{configured_origin.netloc}"
    if configured_origin.scheme == "https" and configured_origin.netloc and origin not in allowed_origins:
        allowed_origins.append(origin)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Tenant-Slug"],
)
ADMIN_APP_ROOT = Path(__file__).resolve().parents[2] / "adminapp"
app.mount("/admin/assets", StaticFiles(directory=ADMIN_APP_ROOT / "assets"), name="admin-assets")
PIZZA_PHOTO_ROOT = Path(__file__).resolve().parents[2] / "app" / "assets" / "pizzas"

# Development-only replay protection. Replace with a shared durable store before
# running multiple workers or exposing the API to production traffic.
_IDEMPOTENCY_TTL_SECONDS = 86_400
_CHECKOUT_RATE_WINDOW_SECONDS = 60
_CHECKOUT_RATE_LIMIT = 10
_idempotency_locks: dict[tuple[int, int, str], asyncio.Lock] = {}
_idempotency_results: dict[tuple[int, int, str], tuple[float, str, dict]] = {}
_checkout_attempts: dict[tuple[int, int], list[float]] = {}


def _enforce_checkout_rate_limit(tenant_id: int, user_id: int) -> None:
    now = time.monotonic()
    recent = [
        timestamp
        for timestamp in _checkout_attempts.get((tenant_id, user_id), [])
        if now - timestamp < _CHECKOUT_RATE_WINDOW_SECONDS
    ]
    if len(recent) >= _CHECKOUT_RATE_LIMIT:
        raise HTTPException(status_code=429, detail="Too many checkout attempts; try again shortly")
    recent.append(now)
    _checkout_attempts[(tenant_id, user_id)] = recent


@app.middleware("http")
async def tenant_scope_middleware(request: Request, call_next):
    slug = request.headers.get("X-Tenant-Slug")
    if not slug:
        request.state.tenant_id = 1
        request.state.bot_token = BOT_TOKEN
        return await call_next(request)
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,78}[a-z0-9])?", slug):
        return JSONResponse(status_code=404, content={"detail": "Restaurant not found"})
    binding = await get_tenant_bot_binding(slug)
    if binding is None or binding["status"] != "active":
        return JSONResponse(status_code=404, content={"detail": "Restaurant not found"})
    tenant_secrets = dict(os.environ)
    tenant_secrets["BOT_TOKEN"] = BOT_TOKEN
    try:
        token = resolve_bot_token(binding["token_secret_ref"], tenant_secrets)
    except BotCredentialError:
        return JSONResponse(status_code=503, content={"detail": "Restaurant bot is not configured"})
    context_token = set_tenant_id(binding["tenant_id"])
    request.state.tenant_id = binding["tenant_id"]
    request.state.bot_token = token
    try:
        return await call_next(request)
    finally:
        reset_tenant_id(context_token)


async def authenticated_user(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict:
    scheme, separator, init_data = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "tma":
        raise HTTPException(status_code=401, detail="Telegram Mini App authorization required")
    try:
        signed = validate_init_data(init_data, request.state.bot_token)
        signed["_tenant_id"] = request.state.tenant_id
        signed["_bot_token"] = request.state.bot_token
        return signed
    except InitDataError as error:
        raise HTTPException(status_code=401, detail="Invalid or expired Telegram initData") from error


async def authenticated_admin(auth: dict = Depends(authenticated_user)) -> dict:
    if not await has_tenant_role(auth["user"]["id"], {"owner", "admin", "manager"}):
        raise HTTPException(status_code=403, detail="Tenant administrator access required")
    return auth


async def authenticated_catalog_admin(auth: dict = Depends(authenticated_user)) -> dict:
    if not await has_tenant_role(auth["user"]["id"], {"owner", "admin"}):
        raise HTTPException(status_code=403, detail="Owner or admin access required")
    return auth


def _catalog_photo_path(filename: str | None) -> str | None:
    if filename is None:
        return None
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(status_code=422, detail="Invalid photo filename")
    photo_root = Path(__file__).resolve().parents[2] / "app" / "assets" / "pizzas"
    path = photo_root / filename
    if not path.is_file() or not path.resolve().is_relative_to(photo_root.resolve()):
        raise HTTPException(status_code=422, detail="Photo is not in the restaurant asset library")
    return f"app/assets/pizzas/{filename}"


@app.get("/admin", include_in_schema=False)
@app.get("/admin/", include_in_schema=False)
async def admin_app():
    return FileResponse(ADMIN_APP_ROOT / "index.html")


@app.get("/api/v1/admin/orders")
async def admin_orders(
    auth: dict = Depends(authenticated_admin),
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    rows = await get_tenant_orders(limit=limit, offset=offset)
    items_by_order = {}
    for item in await get_tenant_order_items([row.id for row in rows]):
        items_by_order.setdefault(item.order_id, []).append({
            "name": item.name, "quantity": item.quantity, "price": float(item.price),
        })
    return [{
        "id": row.id,
        "total": float(row.total_price),
        "status": row.status,
        "delivery_type": row.delivery_type,
        "address": row.address,
        "payment_method": row.payment_method,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "items": items_by_order.get(row.id, []),
        "customer": {"telegram_id": row.telegram_id, "name": row.full_name, "phone": row.phone},
    } for row in rows]


@app.patch("/api/v1/admin/orders/{order_id}/status")
async def admin_update_order_status(order_id: int, payload: dict, auth: dict = Depends(authenticated_admin)):
    if set(payload) != {"status"} or not is_order_status(payload["status"]):
        raise HTTPException(status_code=422, detail="Invalid order status")
    try:
        changed = await set_tenant_order_status(order_id, payload["status"])
    except OrderTransitionError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    if not changed:
        raise HTTPException(status_code=404, detail="Order not found")
    return {"ok": True, "order_id": order_id, "status": payload["status"]}


@app.get("/api/v1/admin/reports/sales")
async def admin_sales_report(
    start: date | None = Query(None, alias="from"),
    end: date | None = Query(None, alias="to"),
    auth: dict = Depends(authenticated_admin),
):
    today = datetime.now(timezone.utc).date()
    end = end or today
    start = start or end - timedelta(days=29)
    if start > end or (end - start).days > 365 or end == date.max:
        raise HTTPException(status_code=422, detail="Выберите период от 1 до 366 дней.")
    return await sales_report(start, end)


@app.get("/api/v1/admin/menu")
async def admin_menu(auth: dict = Depends(authenticated_catalog_admin)):
    rows = await get_admin_catalog()
    return [{
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "price": int(row.price),
        "category": row.category,
        "photo": Path(row.photo_path).name if row.photo_path else None,
        "is_available": bool(row.is_available),
    } for row in rows]


@app.get("/api/v1/admin/menu/photos")
async def admin_menu_photos(auth: dict = Depends(authenticated_catalog_admin)):
    if not PIZZA_PHOTO_ROOT.is_dir():
        return []
    return sorted(path.name for path in PIZZA_PHOTO_ROOT.iterdir()
                  if path.is_file() and path.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"})


@app.post("/api/v1/admin/menu", status_code=201)
async def admin_create_menu_item(payload: AdminMenuCreate, auth: dict = Depends(authenticated_catalog_admin)):
    photo_path = _catalog_photo_path(payload.photo)
    item_id = await create_catalog_item(
        name=payload.name.strip(), description=payload.description,
        price=payload.price, category=payload.category, photo_path=photo_path,
    )
    return {"id": item_id, "ok": True}


@app.patch("/api/v1/admin/menu/{item_id}")
async def admin_update_menu_item(
    item_id: int,
    payload: AdminMenuPatch,
    auth: dict = Depends(authenticated_catalog_admin),
):
    changes = payload.model_dump(exclude_unset=True)
    for field in ("name", "price", "category", "is_available"):
        if field in changes and changes[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} cannot be null")
    if "name" in changes and changes["name"] is not None:
        changes["name"] = changes["name"].strip()
        if not changes["name"]:
            raise HTTPException(status_code=422, detail="name cannot be empty")
    if "photo" in changes:
        changes["photo_path"] = _catalog_photo_path(changes.pop("photo"))
    if "photo" in changes:
        changes.pop("photo")
    if not changes:
        raise HTTPException(status_code=422, detail="No catalog changes supplied")
    changed = await update_catalog_item(item_id, changes)
    if not changed:
        raise HTTPException(status_code=404, detail="Menu item not found")
    return {"ok": True, "id": item_id}


@app.get("/api/v1/menu")
async def menu_endpoint():
    rows = await get_catalog_items()
    return [
        {
            "id": row.id,
            "name": row.name,
            "description": row.description,
            "price": float(row.price),
            "category": row.category,
            "image": f"/api/v1/media/{Path(row.photo_path).name}" if row.photo_path else None,
        }
        for row in rows
    ]


@app.get("/api/v1/media/{filename}")
async def menu_media(filename: str):
    if Path(filename).name != filename or filename in {".", ".."}:
        raise HTTPException(status_code=404, detail="Image not found")
    image_path = PIZZA_PHOTO_ROOT / filename
    if not image_path.is_file() or not image_path.resolve().is_relative_to(PIZZA_PHOTO_ROOT.resolve()):
        raise HTTPException(status_code=404, detail="Image not found")
    return FileResponse(image_path)


@app.post("/api/v1/orders", status_code=201)
async def create_order(
    payload: CheckoutRequest,
    auth: dict = Depends(authenticated_user),
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=16, max_length=128),
):
    if not re.fullmatch(r"[A-Za-z0-9._:-]{16,128}", idempotency_key):
        raise HTTPException(status_code=400, detail="Invalid Idempotency-Key")

    user_id = auth["user"]["id"]
    tenant_id = int(auth.get("_tenant_id", 1))
    cache_key = (tenant_id, user_id, idempotency_key)
    payload_json = json.dumps(payload.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
    lock = _idempotency_locks.setdefault(cache_key, asyncio.Lock())

    async with lock:
        now = time.monotonic()
        for old_key, (expires_at, _, _) in list(_idempotency_results.items()):
            if expires_at <= now:
                _idempotency_results.pop(old_key, None)
                old_lock = _idempotency_locks.get(old_key)
                if old_lock is not None and not old_lock.locked():
                    _idempotency_locks.pop(old_key, None)

        cached = _idempotency_results.get(cache_key)
        if cached:
            if cached[1] != fingerprint:
                raise HTTPException(status_code=409, detail="Idempotency-Key was already used for a different request")
            return cached[2]

        _enforce_checkout_rate_limit(tenant_id, user_id)
        result = await _create_order(payload, auth)
        _idempotency_results[cache_key] = (
            time.monotonic() + _IDEMPOTENCY_TTL_SECONDS,
            fingerprint,
            result,
        )
        return result


async def _create_order(payload: CheckoutRequest, auth: dict):
    if not payload.cart or len(payload.cart) > 30:
        raise HTTPException(status_code=422, detail="Cart must contain between 1 and 30 products")
    cart = {}
    try:
        for raw_id, quantity in payload.cart.items():
            menu_id = int(raw_id)
            if menu_id < 1 or not 1 <= quantity <= 20:
                raise ValueError
            if str(menu_id) in cart:
                raise ValueError
            cart[str(menu_id)] = quantity
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="Invalid cart item")

    user = auth["user"]
    telegram_id = user["id"]
    saved_phone, saved_address = await get_user_checkout_details(telegram_id)
    phone = (payload.phone or saved_phone or "").strip()
    if not phone:
        raise HTTPException(status_code=422, detail="A contact phone number is required")

    language = "uz" if str(user.get("language_code", "")).lower().startswith("uz") else "ru"
    full_name = " ".join(filter(None, (user.get("first_name"), user.get("last_name")))) or str(telegram_id)
    if payload.delivery_type == "pickup":
        address = "Olib ketish" if language == "uz" else "Самовывоз"
    elif payload.location:
        latitude, longitude = payload.location.latitude, payload.location.longitude
        address = f"Геолокация: https://maps.google.com/?q={latitude},{longitude}"
    elif saved_address and saved_address.lower() not in {"самовывоз", "olib ketish"}:
        address = saved_address
    else:
        raise HTTPException(status_code=422, detail="Delivery location or saved address is required")

    payment_method = (
        {"cash": "Наличными курьеру", "card": "Картой курьеру"}
        if language == "ru" else {"cash": "Naqd pul", "card": "Karta orqali"}
    )[payload.payment_method]
    try:
        order_id, total = await save_order(
            telegram_id=telegram_id,
            full_name=full_name,
            phone=phone,
            address=address,
            payment_method=payment_method,
            cart=cart,
            delivery_type=payload.delivery_type,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    notified = False
    bot = Bot(token=auth.get("_bot_token", BOT_TOKEN))
    try:
        from app.database.queries import get_order_items

        items = await get_order_items(order_id)
        notified = await send_order_to_manager(
            bot=bot,
            order_id=order_id,
            telegram_id=telegram_id,
            full_name=full_name,
            phone=phone,
            address=address,
            payment_method=payment_method,
            total_price=float(total),
            items=items,
            delivery_type=payload.delivery_type,
            manager_chat_id=await get_tenant_manager_chat_id(),
        )
    except Exception:
        logging.exception("Order %s was saved but the manager could not be notified", order_id)
    finally:
        await bot.session.close()

    return {
        "order_id": order_id,
        "total": float(total),
        "currency": "UZS",
        "delivery_type": payload.delivery_type,
        "address": address,
        "payment_method": payment_method,
        "manager_notified": notified,
    }


@app.get("/api/v1/orders/{order_id}")
async def get_order(order_id: int, auth: dict = Depends(authenticated_user)):
    row = await get_order_for_user(auth["user"]["id"], order_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return {
        "order_id": row.id,
        "status": row.status,
        "total": float(row.total_price),
        "delivery_type": row.delivery_type,
        "created_at": row.created_at,
    }


@app.delete("/api/v1/me/personal-data", status_code=204)
async def delete_my_personal_data(auth: dict = Depends(authenticated_user)):
    if not db.tenant_schema_ready:
        raise HTTPException(status_code=503, detail="This feature requires the planned database migration")
    await delete_customer_personal_data(auth["user"]["id"])
    return None
