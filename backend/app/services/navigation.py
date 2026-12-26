"""Spoken requests to open a screen. Matched by keywords, not fixed sentences."""
import re

REPLIES = {
    "cart": "Opening your cart.",
    "orders": "Here are your orders.",
    "products": "Opening products.",
    "home": "Going home.",
    "back": "Going back.",
}
# these change something or ask for help, so the normal agent handles them
_OTHER = re.compile(
    r"\b(?:add|remove|delete|put|confirm|cancel|buy|clear|empty|place|status|track|where|"
    r"how|why|warranty|refund|broken|problem|under|below|cheap|budget|premium|best|suggest|recommend)\b"
)
_TARGETS = [
    ("cart", re.compile(r"\b(?:cart|basket|my bag)\b")),
    ("orders", re.compile(r"\b(?:orders|my order|order history|purchases|what i (?:ordered|bought))\b")),
    ("products", re.compile(r"\b(?:products|catalog|catalogue|shop|shopping|store|browse|(?:show|open|see|view|look for) (?:\w+ )?product)\b")),
    ("home", re.compile(r"\b(?:home(?! and| kitchen)|main (?:screen|page|menu))\b")),
    ("back", re.compile(r"\b(?:back|previous)\b")),
]


def navigation_target(text: str):
    t = " ".join(re.sub(r"[^\w\s]", " ", (text or "").lower()).split())
    if not t or len(t.split()) > 10 or _OTHER.search(t):
        return None
    for target, pattern in _TARGETS:
        if pattern.search(t):
            return target
    return None
