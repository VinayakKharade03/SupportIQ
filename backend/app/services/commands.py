"""Runs what Qwen understood, using the existing order code."""
import re

from fastapi import HTTPException

from app.database import SessionLocal
from app.models.catalog import Category
from app.routers.orders import CartAdd, CartRemove, add_to_cart, remove_from_cart, view_cart
from app.services.navigation import REPLIES
from app.services.dialog import propose_named
from app.services.order_chat import STOP, _tokens
from app.services.order_agent import handle_order
from app.services.understand import understand

ALIASES = {"phone": "smartphone", "mobile": "smartphone", "tv": "appliance"}


def _words(text):
    words = re.findall(r"[a-z]+", (text or "").lower())
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def find_category(text):
    """{'group':..} or {'category':..} when the text names one of the shop's categories."""
    said = f" {_words(text)} "
    for alias, slug in ALIASES.items():
        said = said.replace(f" {alias} ", f" {slug} ")
    db = SessionLocal()
    try:
        rows = db.query(Category).all()
    finally:
        db.close()
    slugs = {c.id: c.slug for c in rows}
    for c in sorted(rows, key=lambda c: c.parent_id is None):
        name = c.name if c.parent_id else c.name.split()[0]
        if f" {_words(name)} " in said:
            if c.parent_id:
                return {"group": slugs[c.parent_id], "category": c.slug}
            return {"group": c.slug}
    return None


NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_N = r"(\d{1,2}|one|two|three|four|five)"
AMOUNT = re.compile(rf"\b(?:remove|delete|take out)\s+{_N}\b|\b{_N}\s+(?:units?|packets?|pieces?)\b")


def remove_units(query, amount, user, db):
    """Takes only `amount` units off the matching cart line."""
    items = view_cart(user=user, db=db)["items"]
    if not items:
        return "Your cart is empty."
    wanted = _tokens(query.lower().replace("light", "lite")) - STOP
    scored = [(len(wanted & _tokens(i["name"])), i) for i in items]
    best = max(score for score, _ in scored)
    matches = [i for score, i in scored if score == best]
    if len(matches) > 1:
        return "Which one do you mean? " + ", ".join(i["name"] for i in matches)
    if best == 0 and wanted - {"unit", "product", "packet", "piece"}:
        return "I couldn't find that in your cart."
    item = matches[0]
    left = max(item["quantity"] - amount, 0)
    try:
        remove_from_cart(CartRemove(product_id=item["product_id"], variant_id=item["variant_id"]), user=user, db=db)
        if left:
            add_to_cart(CartAdd(product_id=item["product_id"], variant_id=item["variant_id"], quantity=left), user=user, db=db)
    except HTTPException as e:
        return str(e.detail)
    return f"Removed {item['quantity'] - left} {item['name']}. {left} left in your cart."


def run_command(text, user, db):
    """Returns {'reply': str | None, 'navigate': ...}. reply None means: answer as support."""
    lowered = text.lower()
    # explicit confirm and cancel wording keeps its existing, tested handling
    if re.search(r"\b(?:confirm|place)\b.*\border\b|\bcancel\b.*\border\b", lowered):
        return {"reply": handle_order(text, user, db)}

    r = understand(text)
    print(f"[UNDERSTAND] {r}")
    action, query = r["action"], r["query"].strip()
    if action == "add_to_cart" and not re.search(r"\b(?:add|buy|purchase|order|put|take|want|get|need)\b", lowered):
        action = "show_products"
    if action in ("add_to_cart", "remove_from_cart") and query:
        said = set(_words(lowered).split())
        if not set(_words(query).split()) <= said:
            return {"reply": "Sorry, which product? You can say: buy the first one."}
    REMOVE_SAID = r"\b(?:remove|delete|take out|take off|drop|get rid|clear|empty|don'?t want)\b"
    if action == "remove_from_cart" and not re.search(REMOVE_SAID, lowered):
        return {"reply": "Sorry, did you want to add something or remove it?"}
    number = re.search(r"\border\D{0,10}(\d+)", lowered)

    if action == "open_screen" and r["screen"]:
        return {"reply": REPLIES[r["screen"]], "navigate": r["screen"]}
    if action == "show_products":
        query = re.sub(r"\b(?:good|best|nice|great|some)\b", "", query).strip()
        if _words(query) in ("shoe", "footwear"):
            query = "footwear"
        nav = {"q": query, "sort": r["sort"], "max_price": r["max_price"]}
        found = find_category(query) or find_category(text)
        if found and (not query or find_category(query)):
            nav.update(found, q="")
        elif not query and r["category"]:
            nav.update(find_category(r["category"].replace("-", " ")) or {})
        if not (nav["q"] or nav.get("group") or r["max_price"] or r["sort"]):
            return {"reply": "What are you looking for?"}
        return {"reply": "Here's what I found.", "navigate": nav}
    if action == "add_to_cart" and query:
        return propose_named(query, r["quantity"], r["size"], lowered, user, db)
    if action == "remove_from_cart":
        found = AMOUNT.search(lowered)
        if found and user is not None:
            said = found.group(1) or found.group(2)
            amount = NUMBERS.get(said) or int(said)
            return {"reply": remove_units(query, amount, user, db), "navigate": "cart"}
        return {"reply": handle_order(f"remove {query} from my cart", user, db), "navigate": "cart"}
    if action == "order_status":
        ask = f"status of order {number.group(1)}" if number else "where is my order"
        return {"reply": handle_order(ask, user, db), "navigate": "orders"}
    if action == "cancel_order":
        ask = f"cancel order {number.group(1)}" if number else "cancel my order"
        return {"reply": handle_order(ask, user, db)}
    if action == "confirm_order":
        return {"reply": "To place the order, please say confirm order.", "navigate": "cart"}
    if action == "chat":
        found = find_category(text)
        if found:
            return {"reply": "Here's what I found.", "navigate": dict(found, q="", sort="", max_price=0)}
        return {"reply": "Sorry, what would you like me to do?"}
    if action in ("support", "chat"):
        return {"reply": None}
    return {"reply": "Sorry, what would you like me to do?"}
