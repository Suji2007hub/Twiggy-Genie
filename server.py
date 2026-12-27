"""Twiggy MCP server (Streamable HTTP at /mcp, one bearer token per user). Run: python server.py"""
import os
from typing import TypedDict
import uvicorn
from mcp.server.fastmcp import FastMCP, Context
from starlette.responses import JSONResponse
import core

class Dish(TypedDict):
    dish_id: str; dish: str; restaurant_id: str; restaurant: str; cuisine: str; price: int; eta_min: int
    spice: int; rating: float; veg_type: str; allergens: list[str]; open: bool
class Item(Dish):
    qty: int
class Cart(TypedDict):
    items: list[Item]; total: int; over_budget: bool; eta_min: int
class Preview(Cart):
    confirmation_id: str; expires_in_s: int
class Order(TypedDict):
    order_id: str; status: str; total: int; eta_min: int; items: list[Item]

HOST, PORT = os.environ.get("HOST", "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"), int(os.environ.get("PORT", 8000))
mcp = FastMCP("twiggy", host=HOST, port=PORT, stateless_http=True)

def bearer(headers): return headers.get("authorization", "").removeprefix("Bearer ")
def user(ctx: Context):
    t = bearer(ctx.request_context.request.headers)
    if t not in core.USERS: raise core.Refused("Invalid token")
    return t

@mcp.tool()
def search_restaurants(ctx: Context, max_price: int | None = None, max_eta_min: int | None = None, min_spice: int = 0,
                       veg_only: bool = False, min_rating: float = 0, query: str = "", cuisine: str = "") -> list[Dish]:
    """Find dishes from open restaurants in the user's city that are safe for their diet and allergies.
    query matches dish or restaurant names; max_price is per dish in rupees; spice is 0 to 5."""
    return core.search(user(ctx), max_price, max_eta_min, min_spice, veg_only, min_rating, query, cuisine)

@mcp.tool()
def get_menu(ctx: Context, restaurant_id: str) -> list[Dish]:
    """The dishes at one restaurant that are safe for this user. 'open' false means it can't take orders."""
    return core.search(user(ctx), restaurant_id=restaurant_id, limit=100)

@mcp.tool()
def add_to_cart(ctx: Context, dish_id: str, quantity: int = 1) -> Cart:
    """Set how many of a dish are in the cart (replaces the old quantity; 0 removes it)."""
    return core.add(user(ctx), dish_id, quantity)

@mcp.tool()
def view_cart(ctx: Context) -> Cart:
    """Current cart and total."""
    return core.view(user(ctx))

@mcp.tool()
def preview_order(ctx: Context, acknowledge_high_value: bool = False) -> Preview:
    """Show this to the user and wait for a clear yes before place_order. Set acknowledge_high_value only after
    the user has agreed to a total above 2000 rupees."""
    return core.preview(user(ctx), acknowledge_high_value)

@mcp.tool()
def place_order(ctx: Context, confirmation_id: str) -> Order:
    """Place the previewed order. Only call after the user says yes."""
    return core.place(user(ctx), confirmation_id)

@mcp.tool()
def track_order(ctx: Context, order_id: str) -> Order:
    """Order status."""
    return core.track(user(ctx), order_id)

@mcp.tool()
def cancel_order(ctx: Context, order_id: str) -> Order:
    """Cancel an order that is not yet out for delivery."""
    return core.cancel(user(ctx), order_id)

@mcp.custom_route("/api/eval/token", methods=["POST"])
async def eval_token(req):
    try:
        b = await req.json()
        return JSONResponse({"token": core.new_user(b["diet"], b.get("allergens", []), b["city"], b.get("budget", 500))})
    except (core.Refused, KeyError, TypeError, ValueError, AttributeError) as e:
        return JSONResponse({"error": str(e)}, 400)

def http_app():
    inner = mcp.streamable_http_app()
    async def guard(scope, receive, send):   # reject a missing or wrong token before MCP sees the request
        if scope["type"] == "http" and scope["path"].rstrip("/") == "/mcp":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            if bearer(headers) not in core.USERS:
                return await JSONResponse({"error": "Invalid or missing bearer token"}, 401)(scope, receive, send)
        await inner(scope, receive, send)
    return guard

def run(): uvicorn.run(http_app(), host=HOST, port=PORT)

if __name__ == "__main__":
    import app   # registers the web routes and persistence
    app.server.run()
