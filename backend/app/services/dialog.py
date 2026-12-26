"""Short spoken follow-ups: which size, then read the order back and wait for yes."""
import re
import time

from fastapi import HTTPException

from app.models.catalog import ProductVariant
from app.models.product import Product
from app.routers.orders import CartAdd, add_to_cart, confirm_order, view_cart

_PENDING = {}  # user id -> what CARE just asked
TIMEOUT = 60

YES = re.compile(r"(?:(?:yes|yeah|yep)(?: please)?(?: |$))?(?:place (?:it|the order|my order|order)|confirm(?: it| the order| order)?|go ahead|proceed)?")
NO = re.compile(r"^(?:no|nope|not now|stop|wait|cancel|dont|do not)\b")
CHECKOUT = re.compile(r"\b(?:confirm|place|complete)\b.*\border\b|\bcheck ?out\b")
NOT_CHECKOUT = re.compile(r"\b(?:cancel|where|status|how|dont|do not)\b")
ASKS_SIZE = re.compile(r"^(.+?) is available in sizes (.+?)\. Say")
ASKS_COLOUR = re.compile(r"^(.+?) comes in (.+?)\. Say")
WORDS = {"four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
         "small": "s", "medium": "m", "large": "l", "one": "1", "two": "2", "three": "3"}


def _clean(text):
    return " ".join(re.sub(r"[^\w\s]", "", (text or "").lower()).split())


def _reply(reply, navigate=None):
    return {"reply": reply, "navigate": navigate}


def _is_yes(t):
    return bool(t) and bool(YES.fullmatch(t))


def _read_back(user, db):
    cart = view_cart(user=user, db=db)
    if not cart["items"]:
        return _reply("Your cart is empty.")
    items = ", ".join(f"{i['quantity']} {i['name']}" for i in cart["items"])
    _PENDING[user.id] = {"ask": "place", "total": cart["total"], "items": items, "at": time.time()}
    return _reply(f"Your order is {items}. Total Rs {cart['total']:.0f}. Shall I place it? Say yes or no.", "cart")


def _choose(pending, t, user, db):
    said = t.replace("extra large", "xl")
    tokens = {WORDS.get(w, w) for w in said.split()}
    product = db.query(Product).filter(Product.name == pending["name"]).first()
    if not product:
        return None
    variants = db.query(ProductVariant).filter(ProductVariant.product_id == product.id).all()
    matches = [v for v in variants if (v.size or v.colour).lower() in tokens]
    if len(matches) != 1:
        return None
    try:
        add_to_cart(CartAdd(product_id=product.id, variant_id=matches[0].id, quantity=pending["quantity"]), user=user, db=db)
    except HTTPException as e:
        return _reply(str(e.detail))
    return _reply(f"Added {pending['quantity']} {product.name}, {matches[0].size or matches[0].colour}.", "cart")


def dialog(text, user, db):
    """Handles an answer to CARE's question, or a request to place the order. None: not ours."""
    if user is None:
        return None
    t = _clean(text)
    pending = _PENDING.pop(user.id, None)
    if pending and time.time() - pending["at"] > TIMEOUT:
        pending = None
    if pending:
        if NO.match(t):
            return _reply("Okay, I won't. Your cart is unchanged.")
        if pending["ask"] == "size" and len(t.split()) <= 8 and not t.startswith("remove"):
            chosen = _choose(pending, t, user, db)
            if chosen:
                return chosen
        if pending["ask"] == "checkout" and _is_yes(t):
            return _read_back(user, db)
        if pending["ask"] == "place" and _is_yes(t):
            cart = view_cart(user=user, db=db)
            items = ", ".join(f"{i['quantity']} {i['name']}" for i in cart["items"])
            if (items, cart["total"]) != (pending["items"], pending["total"]):
                return _read_back(user, db)  # cart changed: ask again
            try:
                done = confirm_order(user=user, db=db)
            except HTTPException as e:
                return _reply(str(e.detail))
            return _reply(f"Your order number {done['order_id']} is placed. Total Rs {done['total']:.0f}.", "orders")
    if CHECKOUT.search(t) and not NOT_CHECKOUT.search(t):
        return _read_back(user, db)
    return None


def follow_up(text, action, user):
    """After an add attempt, ask the next question."""
    reply = action["reply"]
    for pattern, kind in ((ASKS_SIZE, "size"), (ASKS_COLOUR, "colour")):
        m = pattern.match(reply)
        if m:
            amount = re.search(r"\b(?:add|buy|order|put)\s+(one|two|three|four|five|\d)\b", text.lower())
            said = amount.group(1) if amount else "1"
            _PENDING[user.id] = {"ask": "size", "name": m.group(1), "quantity": int(WORDS.get(said, said)), "at": time.time()}
            return _reply(f"Which {kind} would you like for {m.group(1)}? We have {m.group(2)}.")
    if reply.startswith("Added"):
        _PENDING[user.id] = {"ask": "checkout", "at": time.time()}
        first = reply.split("\n")[0]
        return _reply(f"{first} Do you want to check out?", action.get("navigate"))
    return action
