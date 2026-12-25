import re

ORDER_KEYWORDS = [
    "order", "buy", "purchase", "add to cart", "checkout",
    "how much", "price", "cost", "want to get", "looking to buy",
    "confirm", "cart", "cheap",
]

# "under 2000", "below rs 1500", "less than 3000": a price limit means shopping
PRICE_LIMIT_PATTERN = re.compile(r"\b(?:under|below|less than|within|up to|upto)\s*(?:rs\.?)?\s*\d")

# "where is my package", "track my parcel", "when will my delivery arrive": order status
ORDER_STATUS_PATTERN = re.compile(
    r"\bwhere(?:'s| is| are)\s+my\s+(?:packages?|parcels?|deliver(?:y|ies)|shipments?)\b"
    r"|\btrack(?:ing)?\s+(?:my\s+)?(?:packages?|parcels?|deliver(?:y|ies)|shipments?)\b"
    r"|\bwhen\s+(?:will|does|is)\s+my\s+(?:packages?|parcels?|deliver(?:y|ies)|shipments?)\b"
)


# "show me shoes", "do you have rice": browsing, unless it is a support question
BROWSE_PATTERN = re.compile(r"\b(?:show me|suggest|recommend|do you (?:have|sell)|looking for|options for)\b")
SUPPORT_PATTERN = re.compile(
    r"\b(?:how|why|warranty|pair|pairing|charge|charging|connect|return|refund|repair|broken|problem|issue|working|support)\b"
)


def classify_intent(text: str) -> str:
    """Returns 'order' or 'support'. Simple keyword-based for now;
    can be upgraded to an LLM-based classifier later."""
    lowered = text.lower()
    if lowered.startswith("add "):
        return "order"
    for keyword in ORDER_KEYWORDS:
        if keyword in lowered:
            return "order"
    if PRICE_LIMIT_PATTERN.search(lowered):
        return "order"
    if ORDER_STATUS_PATTERN.search(lowered):
        return "order"
    if BROWSE_PATTERN.search(lowered) and not SUPPORT_PATTERN.search(lowered):
        return "order"
    return "support"
