"""Turns any sentence into one action the app can do. Qwen chooses; this code checks."""
import json

from app.database import SessionLocal
from app.ml.model_loader import get_llm
from app.models.catalog import Category

ACTIONS = ["open_screen", "show_products", "add_to_cart", "remove_from_cart",
           "order_status", "cancel_order", "confirm_order", "support", "chat", "unsure"]
SCREENS = ["", "cart", "orders", "products", "home", "back"]
SORTS = ["", "price_low", "price_high"]
_categories = None

PROMPT = """You turn a shop customer's sentence into JSON. Actions:
open_screen: open cart, orders, products (whole catalog), home, or go back
show_products: browse, search, suggest or compare things to buy, or open a category
add_to_cart / remove_from_cart: change the cart. query is the product
order_status: where is an order. cancel_order: cancel an order. confirm_order: place the order now
support: a question or problem about a product, pairing, charging, warranty, refund or return
chat: greeting, thanks or goodbye
unsure: unclear, or not about this shop
Fields: query is the product words only. category is one from the list, or empty.
max_price is 0 when not given. sort is price_low for cheap or budget, price_high for premium.
quantity is 1 when not given. size is empty when not given.
Categories: """


def _load_categories():
    global _categories
    if _categories is None:
        db = SessionLocal()
        try:
            _categories = [c.slug for c in db.query(Category).order_by(Category.id)]
        finally:
            db.close()
    return _categories


def _out(action, screen="", query="", category="", max_price=0, sort="", quantity=1, size=""):
    return dict(action=action, screen=screen, query=query, category=category,
                max_price=max_price, sort=sort, quantity=quantity, size=size)


EXAMPLES = [
    ("take me to my basket", _out("open_screen", screen="cart")),
    ("I need a low cost blender under 3000", _out("show_products", query="blender", category="appliance", max_price=3000, sort="price_low")),
    ("my speaker makes a crackling noise", _out("support", query="speaker")),
    ("how do I set up my speaker with my laptop", _out("support", query="speaker")),
    ("put two green tea in my bag", _out("add_to_cart", query="green tea", quantity=2)),
]


def understand(text: str) -> dict:
    categories = _load_categories()
    text_type = {"type": "string"}
    props = {
        "action": {"type": "string", "enum": ACTIONS},
        "screen": {"type": "string", "enum": SCREENS},
        "query": text_type,
        "category": {"type": "string", "enum": [""] + categories},
        "max_price": {"type": "integer"},
        "sort": {"type": "string", "enum": SORTS},
        "quantity": {"type": "integer"},
        "size": text_type,
    }
    messages = [{"role": "system", "content": PROMPT + ", ".join(categories)}]
    for said, answer in EXAMPLES:
        messages += [{"role": "user", "content": said},
                     {"role": "assistant", "content": json.dumps(answer)}]
    messages.append({"role": "user", "content": text})
    try:
        out = get_llm().create_chat_completion(
            messages=messages, temperature=0, max_tokens=120,
            response_format={"type": "json_object",
                             "schema": {"type": "object", "properties": props, "required": list(props)}},
        )
        result = json.loads(out["choices"][0]["message"]["content"])
    except Exception as e:
        print(f"[UNDERSTAND] failed: {e}")
        return _out("unsure")
    if result.get("action") not in ACTIONS:
        return _out("unsure")
    result["quantity"] = min(max(int(result.get("quantity") or 1), 1), 10)
    return result
