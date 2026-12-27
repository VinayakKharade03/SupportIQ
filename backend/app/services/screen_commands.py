"""Commands about what is on screen: 'open the second one', 'add the first one'."""
import re

ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5,
            "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10, "last": -1}
ORDINALS.update({w: n for n, w in enumerate(("seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
                 "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split(), 7)})
_ITEM = re.compile(
    r"\b(open|show|view|select|see|add|buy)\b.*?\b(?:(" + "|".join(ORDINALS) + r")\s+(?:one|item|product)"
    r"|(?:number|item)\s+(\d{1,2}))\b"
)
_CHAT = re.compile(r"\b(?:open|start|show|go to)\b.*\bchat\b")


def screen_command(text: str):
    t = " ".join(re.sub(r"[^\w\s]", " ", (text or "").lower()).split())
    m = _ITEM.search(t)
    if m:
        do = "add" if m.group(1) in ("add", "buy") else "open"
        index = ORDINALS[m.group(2)] if m.group(2) else int(m.group(3))
        return {"reply": "Okay.", "navigate": {"do": do, "index": index}}
    if _CHAT.search(t):
        return {"reply": "Opening support chat.", "navigate": "chat"}
    return None
