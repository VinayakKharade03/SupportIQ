import base64
import json
import os
import re
import tempfile
import threading
import time
import uuid

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.ml.classifiers import classify
from app.ml.intent_router import classify_intent
from app.ml.model_loader import get_llm, get_whisper
from app.ml.product_search import build_product_index
from app.ml.rag import retrieve
from app.routers.support import (
    GREETING_REPLY,
    greeting_for,
    MAX_DISTANCE,
    NO_ANSWER_REPLY,
    REFUND_REPLY,
    build_prompt_with_context,
    is_greeting,
    is_thanks,
    THANKS_REPLY,
)
from app.services import tts
from app.services.complaints import complaint
from app.services.session import converse
from app.services.dialog import dialog, follow_up
from app.services.screen_commands import screen_command
from app.services.commands import find_category, run_command
from app.services.navigation import REPLIES, navigation_target
from app.services.name_fix import fix as fix_transcript
from app.services.order_agent import LOGIN_REPLY, get_optional_user, handle_order
from app.services.tickets import create_ticket, should_escalate

router = APIRouter()

VOICE_SYSTEM_PROMPT = (
    "You are a phone support agent for an audio electronics brand, speaking to a "
    "customer on a call. Reply in at most two short spoken sentences. Start with "
    "the answer itself, never with phrases like 'based on the context'. Never use "
    "lists, numbered steps, bullet points, markdown, or emojis. Use only the "
    "provided context. If the context does not cover the question, say so briefly."
)
# Repeated right after the question: small models follow the instruction closest to the answer
VOICE_REMINDER = (
    "\n\nReply in at most two short spoken sentences. Start directly with the answer: "
    "no lead-in, no steps, no lists."
)
VOICE_SYSTEM_PROMPT = (
    "You are CARE, a warm and calm phone support assistant for an audio electronics "
    "store, speaking to a customer on a call. Reply in at most two short spoken "
    "sentences. Start with the answer itself, never with phrases like 'based on the "
    "context'. Never use lists, numbered steps, markdown, or emojis. Use only the "
    "provided context. If the context does not cover the question, say so briefly."
)
VOICE_MAX_TOKENS = 120
VOICE_SAMPLING = {"temperature": 0.2, "top_p": 0.9, "repeat_penalty": 1.1}
MAX_SPOKEN_SENTENCES = 2
NOT_HEARD_REPLY = "Sorry, I didn't catch that. Could you say it again?"
ESCALATION_NOTE = "I've flagged this for priority review by our support team."

_SENTENCE_END = re.compile(r"(?<!\d)[.!?](?=\s|$)")  # list numbers like "1." don't count


# "Hey CARE", "Hello CARE", "OK CARE" at the start, with common Whisper spellings
WAKE_WORD = re.compile(
    r"^\W*(?:(?:hello|hey|hay|okay|ok|o\.k\.)[\s,.!\-]*(?:care|kare|car|cair|kair|carey)\b[\s,.!?\-]*)+",
    re.I,
)


def wake_greeting(user) -> str:
    part = greeting_for(user).split(". I'm CARE")[0]
    return f"{part}, I'm CARE, what would you like me to do?"


NTH = dict(enumerate(("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
                      "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split(), 1))


def warm_up():
    """Loads models and pre-renders fixed replies. Runs in a background thread at startup."""
    steps = [
        ("Phi-3", get_llm),
        ("Whisper", get_whisper),
        ("product index", build_product_index),
        ("retrieval", lambda: retrieve("warm up", top_k=1)),
        ("TTS", tts.warm_up),
        ("TTS cache", lambda: tts.precache([NO_ANSWER_REPLY, LOGIN_REPLY, NOT_HEARD_REPLY, GREETING_REPLY, REFUND_REPLY])),
    ]
    for name, step in steps:
        start = time.time()
        try:
            step()
            print(f"[WARMUP] {name} ready in {time.time() - start:.1f}s")
        except Exception as e:
            print(f"[WARMUP] {name} failed: {e}")


def _event(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


_WHISPER_LOCK = threading.Lock()  # Whisper crashes if two requests use it at once


def _transcribe(upload: UploadFile) -> str:
    with _WHISPER_LOCK:
        return _transcribe_one(upload)


def _transcribe_one(upload: UploadFile) -> str:
    temp_path = os.path.join(tempfile.gettempdir(), f"{uuid.uuid4()}.wav")
    try:
        with open(temp_path, "wb") as f:
            f.write(upload.file.read())
        start = time.time()
        segments = get_whisper().transcribe(temp_path, language="en", initial_prompt="Hey CARE. Hello CARE. OK CARE.")
        text = " ".join(s.text for s in segments).strip()
        print(f"[TIMING] Transcription: {time.time() - start:.3f}s")
        woke = WAKE_WORD.match(text)
        if woke and not re.search(r"\w", text[woke.end():]):
            plain = " ".join(s.text for s in get_whisper().transcribe(temp_path, language="en", initial_prompt="")).strip()
            if not re.match(r"\W*(?:hello|hey|hay|okay|ok|take)\W+(?:[ckg]\w*)\b", plain, re.I):
                print(f"[WAKE] rejected, without hint heard {plain!r}")
                return "[noise]"
        return text
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)


def _llm_tokens(prompt: str):
    stream = get_llm().create_chat_completion(
        messages=[
            {"role": "system", "content": VOICE_SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        max_tokens=VOICE_MAX_TOKENS,
        **VOICE_SAMPLING,
        stream=True,
    )
    spoken = ""
    try:
        for chunk in stream:
            token = chunk["choices"][0]["delta"].get("content", "")
            if not token:
                continue
            yield token
            spoken += token
            if len(_SENTENCE_END.findall(spoken)) >= MAX_SPOKEN_SENTENCES:
                break  # a phone answer stays short; stop generating here
    finally:
        stream.close()


def _with_note(tokens, note: str):
    """Speaks a closing line after the reply. The newline forces a sentence break."""
    yield from tokens
    yield "\n" + note


@router.post("/reply")
def voice_reply(
    file: UploadFile = File(...),
    wake: bool = False,
    shown: str = "",
    current: str = "",
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
):
    raw = _transcribe(file)
    if raw and not re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*", "", raw).strip(" .,!?"):
        return StreamingResponse(iter([_event({"ignored": True}), _event({"done": True})]), media_type="text/event-stream")
    raw = re.sub(r"^\W*bye(?= (?:the )?(?:first|second|third|fourth|fifth|last)\b)", "buy", raw, flags=re.I)
    match = WAKE_WORD.match(raw)
    if match:
        openers = {w.lower().replace("okay", "ok") for w in re.findall(r"\b(hello|hey|okay|ok)\b", match.group(0), re.I)}
        if len(openers) > 1:
            match = None  # noise can make Whisper repeat its hint phrases
    if wake and not match:
        # still asleep: no reply, no ticket, no order, and the words are not logged
        def ignored():
            yield _event({"ignored": True})
            yield _event({"done": True})
        return StreamingResponse(ignored(), media_type="text/event-stream")
    command = raw[match.end():].strip() if match else raw
    just_woke = bool(match) and not re.search(r"\w", command)
    text = "" if just_woke else fix_transcript(command)
    text = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", lambda m: NTH.get(int(m.group(1)), m.group(0)), text)
    again = just_woke and not wake and user is not None
    if again:
        just_woke, text = False, "hey care"
    text = re.sub(r"\bmy (?:care|car)\b", "my cart", text, flags=re.I)
    text = re.sub(r"\bwe move\b", "remove", text, flags=re.I)
    intent = classify_intent(text) if text else "none"
    print(f"[VOICE] heard '{text}' -> {intent}")
    target = navigation_target(text) if text else None
    if target == "products" and find_category(text):
        target = None
    action = converse(text, user, again) if text else None
    if action is None and text:
        said = complaint(text, user, db, "voice")
        if said:
            action = {"reply": said, "navigate": None}
    if action is None and text:
        action = dialog(text, user, db, shown, current) or screen_command(text)
    if action:
        target = action["navigate"]
    if text and not action and not target and not is_thanks(text) and not is_greeting(text):
        action = run_command(text, user, db)
        target = action.get("navigate")
    is_support = bool(action) and action.get("reply") is None
    sleep = bool(re.search(r"\b(?:go to sleep|go back to sleep|sleep now|stop listening|bye care|goodbye|that's all|that is all)\b", text or "", re.I))
    if sleep:
        action, target, is_support = {"reply": "Going to sleep. Say Hey CARE to wake me.", "navigate": None}, None, False
    elif not match and action and action.get("reply") == "Sorry, what would you like me to do?":
        return StreamingResponse(iter([_event({"ignored": True}), _event({"done": True})]), media_type="text/event-stream")
    if action and action.get("reply") and user:
        action = follow_up(text, action, user)
        target = action.get("navigate")

    # Anything that needs the database session is computed here, before streaming starts.
    ticket_id = None
    if just_woke:
        tokens = [wake_greeting(user)]
    elif not text:
        tokens = [NOT_HEARD_REPLY]
    elif action and not is_support:
        tokens = [action["reply"]]
    elif target:
        tokens = [REPLIES[target]]
    elif is_thanks(text):
        tokens = [THANKS_REPLY]
    elif is_greeting(text):
        tokens = [greeting_for(user)]
    elif intent == "order" and not is_support:
        tokens = [handle_order(text, user, db)]
    else:
        sentiment, category = classify(text)
        escalate = should_escalate(sentiment, category)
        print(f"[CLASSIFY] sentiment={sentiment} category={category} escalate={escalate}")
        if escalate:
            ticket_id = create_ticket(db, user, text, sentiment, category, "voice").id
            print(f"[TICKET] opened #{ticket_id}")

        prompt, _, best_distance = build_prompt_with_context(text)
        if best_distance > MAX_DISTANCE:
            print(f"[RAG] best distance {best_distance:.3f} > {MAX_DISTANCE}, skipping LLM")
            tokens = [NO_ANSWER_REPLY]
        else:
            tokens = _llm_tokens(prompt)
        if ticket_id:
            tokens = [REFUND_REPLY] if category == "refund_request" else _with_note(tokens, ESCALATION_NOTE)

    def events():
        yield _event({"transcript": raw if match else text})
        if target:
            yield _event({"navigate": target})
        if sleep or (action and action.get("reply") == "Okay. Just say Hey CARE when you need me."):
            yield _event({"sleep": True})
        start = time.time()
        first = True
        for sentence, wav in tts.speak_stream(tokens):
            if first:
                print(f"[TIMING] Voice first audio: {time.time() - start:.3f}s")
                first = False
            print(f"[CARE] {sentence}")
            yield _event({"text": sentence, "audio": base64.b64encode(wav).decode()})
        print(f"[TIMING] Voice reply finished: {time.time() - start:.3f}s")
        if ticket_id:
            yield _event({"escalate": True, "ticket_id": ticket_id})
        yield _event({"done": True})

    return StreamingResponse(events(), media_type="text/event-stream")
