"""Complaint flow: find the ordered product, pick the problem, try a fix, then ask before a ticket."""
import re
import time

from app.ml.classifiers import classify
from app.models.order import Order
from app.models.product import Product
from app.services.dialog import NO, YES, _PENDING, _clean
from app.services.tickets import create_ticket

_STATE = {}  # (user id, "chat"/"voice") -> where the complaint is
TIMEOUT = 180

BAD = re.compile(r"\b(?:bad|not good|worst|poor quality|useless|faulty|defective|damaged|broken|"
                 r"not working|stopped working|complain|complaint|struggling|(?:problem|issue) with)\b")
ASKING = re.compile(r"^(?:what|how|why|can|do|does)\b|\bif\b")
NEW_REQUEST = re.compile(r"\b(?:show|add|buy|suggest|compare|search|open|cart|checkout|go to|track)\b")
NUMBERS = {w: n for n, group in enumerate(
    ("1 one first", "2 two second", "3 three third", "4 four fourth", "5 five fifth", "6 six sixth"), 1)
    for w in group.split()}

PROBLEMS = {
    "audio": ["Not charging or not turning on", "Bluetooth or connection trouble", "Poor or no sound"],
    "electronics": ["Not turning on or charging", "Stops working or hangs", "Screen or port problem"],
    "appliance": ["Not turning on", "Overheating or unusual noise", "A part is missing"],
    "clothing": ["Size or fit is wrong", "Colour is different", "Stitching or material is poor"],
    "grocery": ["Expired or stale", "Packaging is open or leaking", "Taste or quality is poor"],
    "beauty": ["Skin or hair reaction", "Leaking or broken seal", "Expired"],
    "other": ["Poor quality", "A part is missing", "Not as described"],
}
COMMON = ["Arrived damaged", "Wrong item received", "Other problem"]
GROUPS = {
    "audio": "earbuds neckband headphones earphones speaker soundbar headset",
    "electronics": "accessory smartphone laptop smartwatch watches",
    "appliance": "appliance",
    "clothing": "mens-clothing womens-clothing kids-clothing footwear sportswear bags",
    "grocery": "staples snacks beverages spices breakfast",
    "beauty": "skincare haircare bath grooming fragrance",
}


def _options(product):
    group = next((g for g, names in GROUPS.items() if product.category in names.split()), "other")
    return PROBLEMS[group] + COMMON


def _numbered(labels):
    return "\n".join(f"{n}. {label}." for n, label in enumerate(labels, 1))


def _bought(user, db):
    """[(order id, product)] from placed orders, newest first, one entry per product."""
    orders = (db.query(Order)
              .filter(Order.user_id == user.id, Order.status.in_(["confirmed", "shipped", "delivered"]))
              .order_by(Order.id.desc()).all())
    seen, found = set(), []
    for order in orders:
        for item in order.items:
            if item.product_id not in seen:
                seen.add(item.product_id)
                found.append((order.id, db.get(Product, item.product_id)))
    return found[:6]


def _choice(t, labels):
    words = t.split()
    if len(words) <= 4:
        for w in words:
            if NUMBERS.get(w, 99) <= len(labels):
                return NUMBERS[w] - 1
    said = {w for w in words if len(w) > 2}
    scores = [len(said & {w for w in _clean(label).split() if len(w) > 2}) for label in labels]
    best = max(scores, default=0)
    return scores.index(best) if best and scores.count(best) == 1 else None


def _set(key, step, **data):
    _STATE[key] = dict(data, step=step, at=time.time())


def _ask_problem(key, order_id, product):
    _set(key, "problem", order=order_id, product=product.id)
    return f"What is the problem with {product.name}?\n{_numbered(_options(product))}\nSay or type the number."


def _confirm_ticket(key, s, product, problem):
    _set(key, "ticket", order=s["order"], product=product.id, problem=problem)
    return f"Shall I raise a ticket for {product.name}, order #{s['order']}, for: {problem}? Yes or no."


def _fix(product, problem):
    """A fix from the product's own documents; generated products only have templates."""
    if (product.slug or "").startswith("gen-") or problem in COMMON:
        return None
    from app.routers.support import NO_ANSWER_REPLY, handle_support  # imported late: support imports chat
    reply = handle_support(f"{product.name}: {problem}. How do I fix it?", None, None)
    return None if reply == NO_ANSWER_REPLY else reply


def complaint(text, user, db, source):
    """The next reply in a complaint, or None if the message is not about one."""
    if user is None:
        return None
    t, key = _clean(text), (user.id, source)
    s = _STATE.pop(key, None)
    if s and (time.time() - s["at"] > TIMEOUT or NEW_REQUEST.search(t)):
        s = None

    if s is None:
        if not BAD.search(t) or ASKING.search(t):
            return None
        bought = _bought(user, db)
        if not bought:
            return None
        _PENDING.pop(user.id, None)
        said = {w for w in t.split() if len(w) > 2} - {"product", "item", "problem", "with", "this"}
        named = [b for b in bought if said & set(_clean(b[1].name).split())]
        if len(named) == 1:
            return "I'm sorry to hear that. " + _ask_problem(key, *named[0])
        if len(bought) == 1:
            order_id, product = bought[0]
            _set(key, "one", order=order_id, product=product.id)
            return f"I'm sorry to hear that. Is the problem with {product.name} from order #{order_id}?"
        _set(key, "pick", items=[(o, p.id) for o, p in bought])
        lines = [f"{p.name}, order {o}" for o, p in bought]
        return f"I'm sorry to hear that. Which product are you struggling with?\n{_numbered(lines)}"

    if t in ("cancel", "stop", "never mind", "nevermind", "leave it"):
        return "Okay, I've stopped. Tell me if you need help later."

    if s["step"] == "pick":
        products = [db.get(Product, pid) for _, pid in s["items"]]
        i = _choice(t, [p.name for p in products])
        if i is None:
            _STATE[key] = s
            return "Please tell me the number of the product, or say stop."
        return _ask_problem(key, s["items"][i][0], products[i])

    product = db.get(Product, s["product"])
    if s["step"] == "one":
        if NO.search(t):
            return "Okay. I only see that product in your placed orders. Tell me the product name and the problem."
        if YES.search(t):
            return _ask_problem(key, s["order"], product)
        _STATE[key] = s
        return "Please say yes or no."

    if s["step"] == "problem":
        labels = _options(product)
        i = _choice(t, labels)
        if i is None:
            if len(t.split()) > 3:
                return _confirm_ticket(key, s, product, text.strip()[:300])
            _STATE[key] = s
            return "Please tell me the number of the problem."
        if labels[i] == "Other problem":
            _set(key, "describe", order=s["order"], product=product.id)
            return "Please describe the problem in one sentence."
        advice = "If you feel unwell, stop using it and see a doctor. " if "reaction" in labels[i] else ""
        fix = _fix(product, labels[i])
        if fix:
            _set(key, "solved", order=s["order"], product=product.id, problem=labels[i])
            return f"{advice}{fix}\n\nDid that solve it?"
        return advice + _confirm_ticket(key, s, product, labels[i])

    if s["step"] == "describe":
        return _confirm_ticket(key, s, product, text.strip()[:300])

    if s["step"] == "solved":
        if NO.search(t):
            return _confirm_ticket(key, s, product, s["problem"])
        if YES.search(t):
            return "I'm glad that fixed it."
        _STATE[key] = s
        return "Did that solve it? Please say yes or no."

    if NO.search(t):
        return "Okay, I haven't raised a ticket."
    if not YES.search(t):
        _STATE[key] = s
        return "Should I raise the ticket? Please say yes or no."
    message = f"Order #{s['order']} | {product.name} | {s['problem']}"
    sentiment, category = classify(message)
    ticket = create_ticket(db, user, message, sentiment, category, source)
    return f"I've raised ticket #{ticket.id}. Our support team will review it."
