import contextvars
import json
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from mcp.server.mcpserver import MCPServer

from backend.database import SessionLocal, User
from backend.commerce import (
    logic_search_restaurants,
    logic_get_menu,
    logic_add_to_cart,
    logic_view_cart,
    logic_preview_order,
    logic_place_order,
    logic_track_order,
    logic_cancel_order,
)

current_mcp_token: contextvars.ContextVar[str] = contextvars.ContextVar("current_mcp_token", default="")

mcp = MCPServer("Twiggy Genie MCP Server")

def _get_mcp_user(db) -> User:
    token = current_mcp_token.get()
    if not token:
        raise ValueError("Unauthorized: Missing Bearer token")
    user = db.query(User).filter(User.token == token).first()
    if not user:
        raise ValueError("Unauthorized: Invalid Bearer token")
    return user

@mcp.tool()
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    spice_min: int | None = None,
    query: str | None = None,
) -> str:
    """Search restaurants and safe dishes matching user's diet, allergens, city, cuisine, price, spice, and ETA."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_search_restaurants(db, user, city, cuisine, max_price, min_rating, max_eta_minutes, spice_min, query)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def get_menu(restaurant_id: str) -> str:
    """Get full menu with prices, spice levels, allergens, and delivery ETA for a restaurant ID (e.g., R001)."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_get_menu(db, user, restaurant_id)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> str:
    """Add a dish (e.g., D0001) to the user's cart. Enforces diet, allergen, and open-restaurant guardrails."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_add_to_cart(db, user, dish_id, quantity)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def view_cart() -> str:
    """View current cart items, quantities, total price, and estimated delivery ETA."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_view_cart(db, user)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def preview_order() -> str:
    """Generate an order summary and a short-lived confirmation_id required before calling place_order."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_preview_order(db, user)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def place_order(confirmation_id: str, high_value_confirmed: bool = False) -> str:
    """Place the order using a valid confirmation_id from preview_order. Requires high_value_confirmed=True if total > 2000."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_place_order(db, user, confirmation_id, high_value_confirmed)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def track_order(order_id: str) -> str:
    """Track the real-time status of an order (PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED)."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_track_order(db, user, order_id)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

@mcp.tool()
def cancel_order(order_id: str) -> str:
    """Cancel an active order before it goes out for delivery."""
    db = SessionLocal()
    try:
        user = _get_mcp_user(db)
        res = logic_cancel_order(db, user, order_id)
        return json.dumps(res, ensure_ascii=False)
    finally:
        db.close()

class MCPBearerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path.startswith("/mcp"):
            auth = request.headers.get("Authorization", "")
            if not auth.startswith("Bearer "):
                return JSONResponse({"error": "Missing Bearer token for /mcp"}, status_code=401)
            token = auth.split(" ", 1)[1].strip()
            db = SessionLocal()
            try:
                user = db.query(User).filter(User.token == token).first()
                if not user:
                    return JSONResponse({"error": "Invalid Bearer token"}, status_code=401)
            finally:
                db.close()
            ctx_token = current_mcp_token.set(token)
            try:
                return await call_next(request)
            finally:
                current_mcp_token.reset(ctx_token)
        return await call_next(request)
