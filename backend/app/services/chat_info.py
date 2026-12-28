"""Read-only answers for the support chat: it informs and suggests, it never changes anything."""
import re

from app.ml.classifiers import classify
from app.services.complaints import complaint
from app.ml.model_loader import get_llm
from app.models.catalog import Brand, Category, ProductVariant
from app.models.product import Product
from app.routers.orders import view_cart
from app.services.commands import find_category
from app.services.tickets import create_ticket
from app.services.order_agent import _format_cart, _named_product, handle_order
from app.services.understand import understand

CANNOT = ("I can give you information here, but I can't change your cart or orders. "
          "Say \"Hey CARE\" and ask, or use the Cart and My orders screens.")


def _details(p, db):
    lines = [p.name, f"Price: Rs {p.price:.0f}", "In stock" if p.stock > 0 else "Out of stock"]
    options = [v.size or v.colour for v in db.query(ProductVariant)
               .filter(ProductVariant.product_id == p.id, ProductVariant.stock > 0).order_by(ProductVariant.id)]
    if options:
        lines.append("Available options: " + ", ".join(options))
    lines += ["", p.description]
    if p.specs:
        lines += ["", "Specifications:"] + [f"- {s.name}: {s.value}" for s in p.specs[:8]]
    return "\n".join(lines)


def _suggest(r, text, db, user):
    query = db.query(Product).filter(Product.is_active.is_(True))
    words = r["query"].lower().split()[:5]
    found = find_category(r["query"]) or find_category(text)
    if not found and r["category"]:
        found = find_category(r["category"].replace("-", " "))
    if found:
        if found.get("category"):
            query = query.filter(Product.category == found["category"])
        else:
            parent = db.query(Category.id).filter(Category.slug == found["group"])
            query = query.filter(Product.category_id.in_(db.query(Category.id).filter(Category.parent_id.in_(parent))))
        if find_category(r["query"]):
            words = []
    if not found and "kitchen" in words:
        found = True
        words = []
        query = query.filter(Product.category.in_(["cookware", "appliance", "storage"]))
    for word in words:
        stem = word[:-1] if len(word) > 3 and word.endswith("s") else word
        query = query.filter(Product.name.ilike(f"%{stem}%") | Product.category.ilike(f"%{stem}%"))
    if r["max_price"]:
        query = query.filter(Product.price <= r["max_price"])
    if not (found or words or r["max_price"]):
        return "What kind of product are you looking for?"
    order = Product.price.desc() if r["sort"] == "price_high" else Product.price
    total = query.count()
    if not total:
        return "I couldn't find a matching product. Try a different word or price limit."
    items = query.order_by(order, Product.id).limit(8).all()
    _LAST[user.id if user else None] = [p.id for p in items]
    lines = [f"- {p.name}: Rs {p.price:.0f}" + ("" if p.stock > 0 else " (out of stock)") for p in items]
    end = "Ask me about any of these by its full name."
    return f"I found {total} matching products. Here are {len(items)}:\n" + "\n".join(lines) + "\n\n" + end


CARE_CASE = re.compile(
    r"\b(?:damaged|defective|wrong (?:item|product|order)|missing|not (?:received|delivered)|"
    r"never (?:arrived|came)|complain(?:t)?|raise a ticket|"
    r"(?:talk|speak) (?:to|with) (?:a |an )?(?:human|person|agent|someone|customer care))\b", re.I)
JUST_ASKING = re.compile(r"^\s*(?:what|how|do you|can i)\b.*\b(?:if|policy)\b", re.I)


def care_case(text, user, db):
    if not CARE_CASE.search(text) or JUST_ASKING.search(text):
        return None
    if user is None:
        return "I'm sorry about this. Please log in so I can raise a ticket for you."
    sentiment, category = classify(text)
    ticket = create_ticket(db, user, text, sentiment, category, "chat")
    return (f"I'm really sorry about this. I've raised ticket #{ticket.id} for our support team to review. "
            "If it's about an order, send me the order number and I can tell you its status.")


COMPARE = re.compile(r"\b(?:difference between|differ|versus|vs|compare)\b", re.I)


_LAST = {}  # user id -> product ids last suggested
PICK = re.compile(r"\bwhich (?:one )?(?:should|would|is (?:better|best))\b|\bwhat (?:should i (?:buy|get|choose|pick)|(?:do|would) you recommend)\b", re.I)
TERMS = {
    "neckband": "A neckband is a pair of wireless earphones joined by a band that rests around your neck.",
    "earbud": "Earbuds are two separate wireless pieces that sit in your ears and charge in a small case.",
    "headphone": "Headphones sit on or over your ears, joined by a band over your head.",
    "soundbar": "A soundbar is a long speaker, usually placed below a TV.",
}


def compare(text, db):
    said = text.lower()
    active = db.query(Product).filter(Product.is_active.is_(True)).order_by(Product.id).all()
    found = {}
    for p in sorted(active, key=lambda p: p.name.lower() not in said):
        base = re.sub(r"\s+\d{3}$", "", p.name.lower())
        if base in said:
            found.setdefault(base, p)
    items = list(found.values())[:3]
    if len(items) >= 2:
        lines = []
        for p in items:
            stock = "in stock" if p.stock > 0 else "out of stock"
            lines.append(f"{p.name}: Rs {p.price:.0f}, {stock}")
            lines += [f"- {s.name}: {s.value}" for s in p.specs[:5]]
        cheap = min(items, key=lambda p: p.price)
        lines += ["", f"{cheap.name} has the lowest price. Our records show no other differences beyond those listed."]
        return "\n".join(lines)
    if any(b.lower() in said for (b,) in db.query(Brand.name)):
        return "Please give me the full names of both products so I can compare them from our records."
    notes = [note for word, note in TERMS.items() if word in said]
    return "\n".join(notes) if len(notes) >= 2 else general_answer(text)


def pick(user, db):
    ids = _LAST.get(user.id if user else None)
    if not ids:
        return None
    items = db.query(Product).filter(Product.id.in_(ids), Product.stock > 0).order_by(Product.price).all()
    if not items:
        return None
    return (f"From that list, {items[0].name} at Rs {items[0].price:.0f} costs the least, and "
            f"{items[-1].name} at Rs {items[-1].price:.0f} costs the most. I don't have ratings, "
            "so tell me what you need it for and check the details of the ones you like.")


def info_reply(text, user, db):
    """A read-only answer, or None to use the normal support answer."""
    said = complaint(text, user, db, "chat")
    if said:
        return said
    case = care_case(text, user, db)
    if case:
        return case
    if COMPARE.search(text):
        return compare(text, db)
    if PICK.search(text):
        picked = pick(user, db)
        if picked:
            return picked
    r = understand(text)
    print(f"[UNDERSTAND] {r}")
    action, lowered = r["action"], text.lower()

    if action in ("add_to_cart", "remove_from_cart", "cancel_order", "confirm_order"):
        return CANNOT
    if action == "order_status" or (action == "open_screen" and r["screen"] == "orders"):
        number = "".join(c for c in lowered if c.isdigit())
        return handle_order(f"status of order {number}" if number else "where is my order", user, db)
    if action == "open_screen" and r["screen"] == "cart":
        return _format_cart(view_cart(user=user, db=db)) if user else "Please log in to see your cart."
    if action == "open_screen":
        return CANNOT if r["screen"] != "products" else "Tell me what you are looking for and I'll suggest products."

    named = _named_product(lowered, db)
    if named and (action == "show_products" or (named.slug or "").startswith("gen-")):
        return _details(named, db)
    if action == "show_products":
        return _suggest(r, text, db, user)
    return None


def general_answer(text):
    """For questions the store documents don't cover."""
    out = get_llm().create_chat_completion(
        messages=[
            {"role": "system", "content":
                "You are CARE, a shop's information assistant. Answer with general knowledge in at most "
                "five short sentences of plain text. Never state this store's prices, stock or policies. "
                "For medical, legal or money matters, say to ask a professional. If it needs live "
                "information, say you don't have it. If unsure, say so."},
            {"role": "user", "content": text},
        ],
        max_tokens=220, temperature=0.3,
    )
    return "General information (not from our store records):\n" + out["choices"][0]["message"]["content"].strip()
