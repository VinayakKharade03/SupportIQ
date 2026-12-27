"""Spoken shopping: find what "this" or "the first one" means, ask, and only then act."""
import json
import re
import time

from fastapi import HTTPException

from app.ml.model_loader import get_llm
from app.models.catalog import ProductVariant
from app.models.product import Product
from app.routers.orders import CartAdd, add_to_cart, confirm_order, view_cart
from app.services.order_agent import _find_products, _named_product

_PENDING = {}  # user id -> the question CARE just asked
TIMEOUT = 60

NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5}
SIZES = {"four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
         "small": "s", "medium": "m", "large": "l"}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "last": -1}
ORDINALS.update({w: n for n, w in enumerate(("seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
                 "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split(), 7)})
ADD = re.compile(r"\b(?:add|buy|purchase|order|take|want|get|put)\b")
NOT_ADD = re.compile(r"\b(?:remove|delete|cancel|where|status|track|dont|do not)\b")
POSITION = re.compile(r"\b(" + "|".join(ORDINALS) + r")\b(?! order)|\b(?:number|item) (\d{1,2})\b")
THIS = re.compile(r"\b(?:this|that|it)\b")
CHECKOUT = re.compile(r"\b(?:confirm|place|complete|finish)\b.*\border\b|\bcheck ?out\b|\bpay now\b")
NO = re.compile(r"\b(?:no|nope|nah|not|dont|cancel|stop|wait|later|never|nahi)\b")
YES = re.compile(r"\b(?:yes|yeah|yep|yup|sure|confirm|confirmed|proceed|go ahead|do it|do that|place it|"
                 r"place the order|place my order|add it|please do|sounds good|of course|definitely|absolutely|correct|haan)\b")
OTHER = re.compile(r"\b(?:but|instead|change|remove|another|show|open|search|what|which|how)\b")


def _clean(text):
    return " ".join(re.sub(r"[^\w\s]", "", (text or "").lower()).split())


def _reply(reply, navigate=None):
    return {"reply": reply, "navigate": navigate}


def _ask(user, kind, question, navigate=None, **data):
    _PENDING[user.id] = dict(data, ask=kind, question=question, at=time.time())
    return _reply(question, navigate)


def _model_says_yes(question, answer):
    try:
        out = get_llm().create_chat_completion(
            messages=[
                {"role": "system", "content": "Decide if the customer agreed to the question. Use other if unsure or off topic."},
                {"role": "user", "content": f"Question: {question}\nCustomer: {answer}"},
            ],
            temperature=0, max_tokens=20,
            response_format={"type": "json_object", "schema": {
                "type": "object", "properties": {"answer": {"type": "string", "enum": ["yes", "no", "other"]}},
                "required": ["answer"]}},
        )
        return json.loads(out["choices"][0]["message"]["content"])["answer"]
    except Exception as e:
        print(f"[DIALOG] {e}")
        return "other"


def _answer(t, pending):
    if NO.search(t):
        return "no"
    if len(t.split()) > 8 or OTHER.search(t):
        return "other"
    if YES.search(t):
        return "yes"
    # placing an order needs clear words; the model may only judge the smaller questions
    return "other" if pending["ask"] == "place" else _model_says_yes(pending["question"], t)


def _offer(user, db, product, quantity, size, said):
    """Ask for the size or colour if needed, then ask before adding."""
    variants = db.query(ProductVariant).filter(
        ProductVariant.product_id == product.id, ProductVariant.stock > 0).order_by(ProductVariant.id).all()
    has_options = db.query(ProductVariant).filter(ProductVariant.product_id == product.id).first()
    variant = None
    if has_options:
        if not variants:
            return _reply(f"Sorry, {product.name} is out of stock.")
        words = {SIZES.get(w, w) for w in said.replace("extra large", "xl").split()}
        if size:
            words.add(size.lower())
        matches = [v for v in variants if (v.size or v.colour).lower() in words]
        if len(matches) != 1:
            options = ", ".join(v.size or v.colour for v in variants)
            kind = "size" if variants[0].size else "colour"
            return _ask(user, "option", f"Which {kind} of {product.name}? We have {options}.",
                        product=product.id, quantity=quantity)
        variant = matches[0]
    elif product.stock <= 0:
        return _reply(f"Sorry, {product.name} is out of stock.")
    label = f", {variant.size or variant.colour}," if variant else ""
    price = (variant.price if variant else product.price) * quantity
    return _ask(user, "add", f"Should I add {quantity} {product.name}{label} for Rs {price:.0f} to your cart?",
                product=product.id, quantity=quantity, variant=variant.id if variant else None)


def _quantity(t):
    m = re.search(r"\b(two|three|four|five)\b|\b(?:add|buy|order|take|get|put) ([2-9])\b", t)
    return (NUMBERS.get(m.group(1)) or int(m.group(2))) if m else 1


def _size_in(t):
    m = re.search(r"\bsize (\w+)\b", t)
    return SIZES.get(m.group(1), m.group(1)) if m else ""


def _pointed_at(t, user, db, shown, current):
    """'add this', 'buy the second one': the product on screen. None if not that kind of request."""
    if not ADD.search(t) or NOT_ADD.search(t):
        return None
    position = POSITION.search(t)
    if not position and not THIS.search(t):
        return None
    ids = [int(x) for x in shown.split(",") if x.isdigit()]
    product = None
    if position:
        number = ORDINALS[position.group(1)] if position.group(1) else int(position.group(2))
        index = len(ids) - 1 if number < 0 else number - 1
        if 0 <= index < len(ids):
            product = db.get(Product, ids[index])
    elif current.isdigit():
        product = db.get(Product, int(current))
    if product is None:
        return _reply("Which one? Open a product, or say the first or second one from a list.")
    return _offer(user, db, product, _quantity(t), _size_in(t), "size " + _size_in(t) if _size_in(t) else "")


def propose_named(query, quantity, size, said, user, db):
    """A product named aloud: ask before adding the best match."""
    if user is None:
        return _reply("Please log in first.")
    said = _clean(said)
    product = _named_product(said, db)
    if product is None:
        matches, _, _ = _find_products(query.lower())
        product = db.get(Product, matches[0]["id"]) if matches else None
    if product is None:
        return _reply("I couldn't find that product. Show me the list and say which one.")
    return _offer(user, db, product, quantity, size or _size_in(said), said if _size_in(said) else "")


def _read_back(user, db):
    cart = view_cart(user=user, db=db)
    if not cart["items"]:
        return _reply("Your cart is empty.")
    items = ", ".join(f"{i['quantity']} {i['name']}" for i in cart["items"])
    return _ask(user, "place", f"Your order is {items}. Total Rs {cart['total']:.0f}. Shall I place it?",
                "cart", items=items, total=cart["total"])


def _agreed(pending, user, db):
    try:
        if pending["ask"] == "add":
            add_to_cart(CartAdd(product_id=pending["product"], quantity=pending["quantity"],
                                variant_id=pending["variant"]), user=user, db=db)
            return _reply(f"Added to your cart.", "cart")
        if pending["ask"] == "checkout":
            return _read_back(user, db)
        cart = view_cart(user=user, db=db)
        items = ", ".join(f"{i['quantity']} {i['name']}" for i in cart["items"])
        if (items, cart["total"]) != (pending["items"], pending["total"]):
            return _read_back(user, db)  # cart changed, ask again
        done = confirm_order(user=user, db=db)
        return _reply(f"Your order number {done['order_id']} is placed. Total Rs {done['total']:.0f}.", "orders")
    except HTTPException as e:
        return _reply(str(e.detail))


def _compare(t, db, shown):
    """Compares listed products by position, using database facts only."""
    ids = [int(x) for x in shown.split(",") if x.isdigit()]
    first = re.search(r"\bfirst (two|three|2|3)\b", t)
    if first:
        positions = list(range(1, (3 if first.group(1) in ("three", "3") else 2) + 1))
    else:
        positions = [ORDINALS[w] for w in re.findall("|".join(ORDINALS), t)]
    chosen = [ids[n - 1 if n > 0 else n] for n in positions if ids and -1 <= n <= len(ids) and n]
    items = [db.get(Product, i) for i in chosen]
    if len(items) < 2:
        return None
    lines = [f"{p.name} costs Rs {p.price:.0f} and is {'in stock' if p.stock > 0 else 'out of stock'}." for p in items]
    cheap = min(items, key=lambda p: p.price)
    return _reply(" ".join(lines) + f" The cheapest is {cheap.name}.")


def dialog(text, user, db, shown="", current=""):
    """Answers to CARE's questions, pointing at the screen, and checkout. None: not ours."""
    if user is None:
        return None
    t = _clean(text)
    pending = _PENDING.pop(user.id, None)
    if pending and time.time() - pending["at"] > TIMEOUT:
        pending = None
    if re.search(r"\b(?:suggest|show|compare|difference|find|search|look|open|go|list)\b", t):
        pending = None  # a new request, not an answer
    if re.search(r"\b(?:compare|difference)\b", t):
        compared = _compare(t, db, shown)
        if compared:
            return compared
    new_request = ADD.search(t) and (POSITION.search(t) or re.search(r"\b(?:this|that)\b", t))
    if pending and not new_request:
        if pending["ask"] == "option":
            if NO.search(t):
                return _reply("Okay, nothing added.")
            product = db.get(Product, pending["product"])
            chosen = _offer(user, db, product, pending["quantity"], "", t)
            if len(t.split()) <= 8:
                return chosen
        else:
            answer = _answer(t, pending)
            if answer == "yes":
                return _agreed(pending, user, db)
            if answer == "no":
                return _reply("Okay, I won't.")
            if len(t.split()) <= 3:
                _PENDING[user.id] = pending
                return _reply("Sorry, please say yes or no. " + pending["question"])
    if CHECKOUT.search(t) and not NOT_ADD.search(t):
        return _read_back(user, db)
    return _pointed_at(t, user, db, shown, current)


def follow_up(text, action, user):
    """After something was added, offer checkout."""
    if action["reply"].startswith("Added"):
        return _ask(user, "checkout", "Added to your cart. Do you want to check out?", action.get("navigate"))
    return action
