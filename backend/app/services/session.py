"""Keeps a conversation going: resume an open question, and ask before ending."""
import re
import time

from app.services.dialog import NO, TIMEOUT, YES, _PENDING, _clean

_ASKED = {}  # user id -> "resume" or "end" question
SLEEP = "Okay. Just say Hey CARE when you need me."
THANKS = re.compile(r"(?:(?:ok|okay|no) )?(?:thank you|thanks|thank)(?: so much| very much| a lot| care| for your help| for the help)*")


def _say(reply):
    return {"reply": reply, "navigate": None}


def converse(text, user, again):
    """A reply about the conversation itself, or None to handle the words normally."""
    if user is None:
        return None
    t = _clean(text)
    asked = _ASKED.pop(user.id, None)
    if asked and time.time() - asked["at"] < TIMEOUT:
        if asked["kind"] == "end":
            if NO.search(t):
                return _say("Okay. What else can I do for you?")
            if YES.search(t) or THANKS.fullmatch(t) or t in ("ok", "okay"):
                return _say(SLEEP)
        elif asked["pending"]:
            if NO.search(t) or "else" in t.split():
                return _say("Okay. What would you like to do?")
            _PENDING[user.id] = dict(asked["pending"], at=time.time())
            if YES.search(t) or "continue" in t.split():
                return _say(asked["pending"]["question"])

    if again:
        pending = _PENDING.pop(user.id, None)
        _ASKED[user.id] = {"kind": "resume", "pending": pending, "at": time.time()}
        if pending:
            return _say(f"I'm still here. I had asked: {pending['question']} Shall we continue, or do something else?")
        return _say("I'm still here. What would you like to do next?")

    if THANKS.fullmatch(t) and not (t.startswith("no ") and user.id in _PENDING):
        _PENDING.pop(user.id, None)
        _ASKED[user.id] = {"kind": "end", "at": time.time()}
        return _say("You're welcome. Should I end our conversation?")
    return None
