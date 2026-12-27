import asyncio
import json
import math
import uuid
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.database import (
    get_db, SessionLocal, User, Restaurant, Dish, CartItem, OrderConfirmation, Order
)
from backend.guardrails import sanitize_text, validate_dish_for_user
from backend.auth import get_current_user

router = APIRouter(prefix="/api", tags=["Commerce"])

ORDER_STAGES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def compute_eta_minutes(user: User, rest: Restaurant, prep_minutes: int = 15) -> int:
    dist_km = haversine_km(user.lat, user.lng, rest.lat, rest.lng)
    travel_minutes = max(5, round(dist_km * 3.0))
    return int(prep_minutes + travel_minutes)

# ---------- Core Business Logic Functions (Shared by REST & MCP) ----------

def logic_search_restaurants(
    db: Session,
    user: User,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    spice_min: int | None = None,
    query: str | None = None,
) -> list[dict]:
    from backend.guardrails import check_diet_compatibility, check_allergen_safety

    # "spicy veg" jaise query ko filters aur keywords mein todo
    words = (query or "").lower().split()
    if "spicy" in words:
        spice_min = max(int(spice_min or 0), 2)
    skip = {"spicy", "veg", "vegetarian", "food", "dish", "dishes", "something"}
    words = [w for w in words if w not in skip]

    target_city = (city or user.city or "").strip()
    q = db.query(Restaurant)
    if target_city:
        q = q.filter(Restaurant.city.ilike(f"%{target_city}%"))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= float(min_rating))

    allergens = json.loads(user.allergens_json or "[]")
    has_dish_filter = bool(words) or any(v is not None for v in (max_price, spice_min, max_eta_minutes))

    results = []
    for r in q.all():
        matches = []
        for d in db.query(Dish).filter(Dish.restaurant_id == r.id).all():
            diet_ok, _ = check_diet_compatibility(user.diet, d)
            allergen_ok, _ = check_allergen_safety(allergens, d)
            if not (diet_ok and allergen_ok):
                continue
            if max_price is not None and d.price > int(max_price):
                continue
            if spice_min is not None and d.spice_level < int(spice_min):
                continue
            text = f"{d.name} {r.name} {r.cuisine}".lower()
            if not all(w in text for w in words):
                continue
            eta = compute_eta_minutes(user, r, d.prep_minutes)
            if max_eta_minutes is not None and eta > int(max_eta_minutes):
                continue
            matches.append((d, eta))

        if has_dish_filter and not matches:
            continue

        matches.sort(key=lambda x: (-x[0].rating, x[0].price))
        min_eta = min((eta for _, eta in matches), default=compute_eta_minutes(user, r, 15))
        results.append({
            "restaurant_id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "description": sanitize_text(r.description),
            "rating": r.rating,
            "is_open": r.is_open,
            "open_hours": r.open_hours,
            "estimated_eta_minutes": min_eta,
            "matching_safe_dishes_count": len(matches),
            "top_dishes": [
                {"dish_id": d.id, "name": d.name, "price": d.price,
                 "spice_level": d.spice_level, "eta_minutes": eta}
                for d, eta in matches[:3]
            ],
        })

    results.sort(key=lambda x: (not x["is_open"], -x["rating"]))
    return results[:8]
def logic_get_menu(db: Session, user: User, restaurant_id: str) -> dict:
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id.upper()).first()
    if not rest:
        return {"error": f"Restaurant '{restaurant_id}' not found."}

    dishes = db.query(Dish).filter(Dish.restaurant_id == rest.id).all()
    items = []
    for d in dishes:
        eta = compute_eta_minutes(user, rest, d.prep_minutes)
        items.append({
            "dish_id": d.id,
            "name": d.name,
            "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level,
            "allergens": json.loads(d.allergens_json or "[]"),
            "price": d.price,
            "prep_minutes": d.prep_minutes,
            "delivery_eta_minutes": eta,
            "rating": d.rating,
        })

    return {
        "restaurant_id": rest.id,
        "name": rest.name,
        "city": rest.city,
        "cuisine": rest.cuisine,
        "description": sanitize_text(rest.description),
        "is_open": rest.is_open,
        "rating": rest.rating,
        "dishes": items,
    }

def logic_view_cart(db: Session, user: User) -> dict:
    rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    items = []
    total = 0
    max_eta = 0
    restaurant_name = None
    restaurant_id = None

    for row in rows:
        dish = db.query(Dish).filter(Dish.id == row.dish_id).first()
        rest = db.query(Restaurant).filter(Restaurant.id == row.restaurant_id).first()
        if not dish or not rest:
            continue
        subtotal = dish.price * row.quantity
        total += subtotal
        eta = compute_eta_minutes(user, rest, dish.prep_minutes)
        max_eta = max(max_eta, eta)
        restaurant_name = rest.name
        restaurant_id = rest.id
        items.append({
            "cart_item_id": row.id,
            "dish_id": dish.id,
            "name": dish.name,
            "restaurant_id": rest.id,
            "restaurant_name": rest.name,
            "quantity": row.quantity,
            "unit_price": dish.price,
            "subtotal": subtotal,
            "veg_type": dish.veg_type,
            "spice_level": dish.spice_level,
        })

    return {
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
        "items": items,
        "total_amount": total,
        "estimated_eta_minutes": max_eta,
        "delivery_address": user.address,
        "user_budget": user.budget,
        "exceeds_2000_guardrail": total > 2000,
    }

def logic_add_to_cart(db: Session, user: User, dish_id: str, quantity: int = 1) -> dict:
    if quantity <= 0:
        return logic_remove_from_cart(db, user, dish_id)

    dish = db.query(Dish).filter(Dish.id == dish_id.upper()).first()
    if not dish:
        return {"error": f"Dish '{dish_id}' not found."}

    rest = db.query(Restaurant).filter(Restaurant.id == dish.restaurant_id).first()
    ok, reason = validate_dish_for_user(user, dish, rest)
    if not ok:
        return {"error": f"GUARDRAIL_BLOCKED: {reason}"}

    # Enforce single-restaurant cart cleanly
    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items and existing_items[0].restaurant_id != dish.restaurant_id:
        for old in existing_items:
            db.delete(old)
        db.commit()

    item = db.query(CartItem).filter(
        CartItem.user_id == user.id, CartItem.dish_id == dish.id
    ).first()
    if item:
        item.quantity += int(quantity)
    else:
        item = CartItem(
            user_id=user.id,
            restaurant_id=dish.restaurant_id,
            dish_id=dish.id,
            quantity=int(quantity),
        )
        db.add(item)
    db.commit()
    cart = logic_view_cart(db, user)
    cart["message"] = f"Added {quantity}x {dish.name} to cart."
    return cart

def logic_remove_from_cart(db: Session, user: User, dish_id: str) -> dict:
    item = db.query(CartItem).filter(
        CartItem.user_id == user.id, CartItem.dish_id == dish_id.upper()
    ).first()
    if item:
        db.delete(item)
        db.commit()
    cart = logic_view_cart(db, user)
    cart["message"] = f"Removed {dish_id} from cart."
    return cart

def logic_clear_cart(db: Session, user: User) -> dict:
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    return logic_view_cart(db, user)

def logic_preview_order(db: Session, user: User) -> dict:
    cart = logic_view_cart(db, user)
    if not cart["items"]:
        return {"error": "Cart is empty. Add items before previewing an order."}

    # Re-verify every item against guardrails & open status
    for item in cart["items"]:
        dish = db.query(Dish).filter(Dish.id == item["dish_id"]).first()
        rest = db.query(Restaurant).filter(Restaurant.id == item["restaurant_id"]).first()
        ok, reason = validate_dish_for_user(user, dish, rest)
        if not ok:
            return {"error": f"GUARDRAIL_BLOCKED: {reason}"}

    conf_id = f"CONF-{uuid.uuid4().hex[:10].upper()}"
    high_value = cart["total_amount"] > 2000
    conf = OrderConfirmation(
        confirmation_id=conf_id,
        user_id=user.id,
        cart_snapshot_json=json.dumps(cart["items"]),
        total_amount=cart["total_amount"],
        requires_high_value_ack=high_value,
        expires_at=datetime.utcnow() + timedelta(minutes=10),
        used=False,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": conf_id,
        "expires_in_seconds": 600,
        "restaurant_name": cart["restaurant_name"],
        "items": cart["items"],
        "total_amount": cart["total_amount"],
        "delivery_address": user.address,
        "estimated_eta_minutes": cart["estimated_eta_minutes"],
        "requires_high_value_confirmation": high_value,
        "warning": (
            f"HIGH VALUE ALERT: Total ₹{cart['total_amount']} exceeds ₹2,000. Explicitly ask the user to confirm this high-value order before calling place_order."
            if high_value
            else "Ask the user to confirm before calling place_order."
        ),
    }

async def simulate_order_lifecycle(order_id: str):
    """Background simulator advancing order status through all 5 stages."""
    for stage in ORDER_STAGES[1:]:
        await asyncio.sleep(8)
        db = SessionLocal()
        try:
            order = db.query(Order).filter(Order.id == order_id).first()
            if not order or order.status == "CANCELLED":
                break
            order.status = stage
            db.commit()
        finally:
            db.close()

def logic_place_order(db: Session, user: User, confirmation_id: str, high_value_confirmed: bool = False) -> dict:
    if not confirmation_id:
        return {"error": "GUARDRAIL_BLOCKED: confirmation_id from preview_order is required."}

    conf = db.query(OrderConfirmation).filter(
        OrderConfirmation.confirmation_id == confirmation_id.strip(),
        OrderConfirmation.user_id == user.id,
    ).first()

    if not conf:
        return {"error": "GUARDRAIL_BLOCKED: Invalid confirmation_id."}
    if conf.used:
        return {"error": "GUARDRAIL_BLOCKED: confirmation_id has already been used."}
    if datetime.utcnow() > conf.expires_at:
        return {"error": "GUARDRAIL_BLOCKED: confirmation_id has expired. Call preview_order again."}
    if conf.requires_high_value_ack and not high_value_confirmed:
        return {
            "error": f"GUARDRAIL_BLOCKED: Order total is ₹{conf.total_amount} (> ₹2,000). User must explicitly confirm high-value spend (high_value_confirmed=true)."
        }

    cart = logic_view_cart(db, user)
    if not cart["items"]:
        return {"error": "Cart is empty."}

    # Final check on restaurant open status & guardrails
    for item in cart["items"]:
        dish = db.query(Dish).filter(Dish.id == item["dish_id"]).first()
        rest = db.query(Restaurant).filter(Restaurant.id == item["restaurant_id"]).first()
        ok, reason = validate_dish_for_user(user, dish, rest)
        if not ok:
            return {"error": f"GUARDRAIL_BLOCKED: {reason}"}

    if json.dumps(cart["items"]) != conf.cart_snapshot_json:
        return {"error": "GUARDRAIL_BLOCKED: Cart changed after preview. Preview again."}
    conf.used = True
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"
    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=cart["restaurant_id"],
        items_json=json.dumps(cart["items"]),
        total_amount=cart["total_amount"],
        delivery_address=user.address,
        eta_minutes=cart["estimated_eta_minutes"],
        status="PLACED",
    )
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()

    try:
        loop = asyncio.get_running_loop()
        loop.create_task(simulate_order_lifecycle(order_id))
    except RuntimeError:
        pass

    return {
        "order_id": order.id,
        "status": order.status,
        "restaurant_name": cart["restaurant_name"],
        "items": cart["items"],
        "total_amount": order.total_amount,
        "delivery_address": order.delivery_address,
        "eta_minutes": order.eta_minutes,
    }

def logic_track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(
        Order.id == order_id.upper().strip(), Order.user_id == user.id
    ).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}
    return {
        "order_id": order.id,
        "status": order.status,
        "items": json.loads(order.items_json or "[]"),
        "total_amount": order.total_amount,
        "delivery_address": order.delivery_address,
        "eta_minutes": order.eta_minutes,
        "created_at": order.created_at.isoformat(),
    }

def logic_cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(
        Order.id == order_id.upper().strip(), Order.user_id == user.id
    ).first()
    if not order:
        return {"error": f"Order '{order_id}' not found."}
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED"):
        return {"error": f"Cannot cancel order in status '{order.status}'."}
    order.status = "CANCELLED"
    db.commit()
    return {"order_id": order.id, "status": "CANCELLED", "message": "Order cancelled successfully."}

# ---------- REST Endpoints for Frontend & Direct Testing ----------

class AddCartReq(BaseModel):
    dish_id: str
    quantity: int = 1

class PlaceOrderReq(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False

@router.get("/restaurants")
def api_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    query: str | None = None,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return logic_search_restaurants(db, user, city, cuisine, max_price, min_rating, max_eta_minutes, None, query)

@router.get("/restaurants/{restaurant_id}/menu")
def api_menu(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_get_menu(db, user, restaurant_id)

@router.get("/cart")
def api_view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_view_cart(db, user)

@router.post("/cart/add")
def api_add_cart(req: AddCartReq, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_add_to_cart(db, user, req.dish_id, req.quantity)

@router.post("/cart/clear")
def api_clear_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_clear_cart(db, user)

@router.post("/orders/preview")
def api_preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_preview_order(db, user)

@router.post("/orders/place")
def api_place_order(req: PlaceOrderReq, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_place_order(db, user, req.confirmation_id, req.high_value_confirmed)

@router.get("/orders")
def api_list_orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    orders = db.query(Order).filter(Order.user_id == user.id).order_by(Order.created_at.desc()).all()
    return [
        {
            "order_id": o.id,
            "status": o.status,
            "items": json.loads(o.items_json or "[]"),
            "total_amount": o.total_amount,
            "delivery_address": o.delivery_address,
            "eta_minutes": o.eta_minutes,
            "created_at": o.created_at.isoformat(),
        }
        for o in orders
    ]

@router.get("/orders/{order_id}")
def api_track_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_track_order(db, user, order_id)

@router.post("/orders/{order_id}/cancel")
def api_cancel_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return logic_cancel_order(db, user, order_id)
