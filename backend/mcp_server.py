"""Twiggy's eight tools, exposed over authenticated Streamable HTTP."""
import os
from typing import Literal, Annotated
from pydantic import Field
from mcp.server.fastmcp import FastMCP
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token
from . import commerce as c
from .models import *

BASE_URL=(os.getenv("PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL") or "http://127.0.0.1:8000").rstrip("/")

class TwiggyTokenVerifier(TokenVerifier):
    async def verify_token(self, token: str) -> AccessToken | None:
        authenticated=c.authenticate(token)
        if not authenticated:return None
        uid,expiry=authenticated
        return AccessToken(token=token,client_id=uid,subject=uid,scopes=["commerce"],expires_at=expiry)

mcp=FastMCP("Twiggy Commerce",host="0.0.0.0",stateless_http=True,json_response=True,
            token_verifier=TwiggyTokenVerifier(),
            auth=AuthSettings(issuer_url=BASE_URL,resource_server_url=BASE_URL+"/mcp",required_scopes=["commerce"]),
            instructions="Only use structured catalogue fields. Respect profile constraints. Preview and receive explicit user confirmation before placing an order.")

def uid():
    token=get_access_token()
    if not token:raise ValueError("Authentication required")
    return token.client_id

@mcp.tool()
def search_restaurants(query: str="", city: str|None=None, cuisine: str|None=None,
                       max_price: Annotated[int,Field(ge=1)]|None=None,
                       min_rating: Annotated[float,Field(ge=0,le=5)]=0,
                       max_eta: Annotated[int,Field(ge=1)]|None=None,
                       min_spice: Annotated[int,Field(ge=1,le=5)]=1,
                       max_spice: Annotated[int,Field(ge=1,le=5)]=5,
                       diet: Diet|None=None,exclude_allergens: list[str]|None=None,
                       limit: Annotated[int,Field(ge=1,le=30)]=10) -> list[Restaurant]:
    """Find open restaurants in the user's city and safe dishes. Price is per dish, ETA in minutes, spice 1–5. Optional query matches dish, cuisine or restaurant name."""
    return c.search(uid(),SearchArgs(query=query,city=city,cuisine=cuisine,max_price=max_price,min_rating=min_rating,
                                    max_eta=max_eta,min_spice=min_spice,max_spice=max_spice,diet=diet,
                                    exclude_allergens=exclude_allergens or [],limit=limit))

@mcp.tool()
def get_menu(restaurant_id: str) -> Restaurant:
    """Get a restaurant's menu filtered to the user's diet and allergens. Closed restaurants are marked closed."""
    return c.menu(uid(),restaurant_id)

@mcp.tool()
def add_to_cart(dish_id: str, quantity: Annotated[int,Field(ge=0,le=100)]=1,
                operation: Literal["add","set","remove"]="add") -> Cart:
    """Add quantity, set an absolute quantity, or remove a dish. Validates diet, allergens, budget, open status and user city in code."""
    return c.change_cart(uid(),CartArgs(dish_id=dish_id,quantity=quantity,operation=operation))

@mcp.tool()
def view_cart() -> Cart:
    """Show the current user's cart, estimate and total."""
    return c.cart(uid())

@mcp.tool()
def preview_order() -> Preview:
    """Validate the current cart and return a private, single-use confirmation ID valid for five minutes. Show the cart and wait for user approval."""
    return c.preview(uid())

@mcp.tool()
def place_order(confirmation_id: str, extra_confirmation: bool=False) -> Order:
    """Place only after the human confirmed the latest preview. For totals above ₹2,000 obtain a second explicit confirmation and then set extra_confirmation true."""
    return c.place(uid(),PlaceArgs(confirmation_id=confirmation_id,extra_confirmation=extra_confirmation))

@mcp.tool()
def track_order(order_id: str) -> Order:
    """Track an order owned by the authenticated user."""
    return c.track(uid(),order_id)

@mcp.tool()
def cancel_order(order_id: str) -> Order:
    """Cancel an owned order before preparation starts."""
    return c.cancel(uid(),order_id)
