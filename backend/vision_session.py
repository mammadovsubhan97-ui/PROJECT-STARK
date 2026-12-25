"""Look-session rules for the MacBook camera.

The camera opens only after the owner allows it. One JPEG may be sent for a
look, a document read, or an explicit change of object. Follow-up questions
reuse that frame. Nothing in this module writes an image to disk.
"""

import base64
import re
import time

MIN_GAP_SECONDS = 3.0
VISION_TIMEOUT_SECONDS = 4.0

NO_FRAME = (
    "No camera frame is available. Say that you cannot see anything. "
    "Do not invent an object, a colour, a shape, or any text."
)
WAITING = (
    "A camera frame is being captured for the owner's question. "
    "Do not describe a scene until that frame arrives. "
    "If it does not arrive, say that you cannot see anything."
)
SEE_FRAME = (
    "The camera preview is on and this frame is from it. Do not say the camera is off or unavailable. "
    "Answer the owner's question using only that frame. "
    "If the frame does not show the answer, say that you cannot tell. Do not invent details."
)
REUSE_FRAME = (
    "Use the camera frame already sent for this look. "
    "Do not invent anything that was not visible in that frame."
)
STOPPED = (
    "The camera is off and the last frame has been discarded. "
    "Say that you are no longer looking. Do not describe a scene."
)

CAMERA_TOOL = {
    "name": "analyze_current_camera",
    "description": (
        "Captures one fresh frame from the owner's authorized camera. "
        "Call this before answering when he asks what is physically visible, "
        "what you can see, what he is holding, or what is in front of him right now. "
        "Do not call it for greetings, the time, the weather, memories, or any question "
        "that is not about the current physical scene."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "question": {
                "type": "STRING",
                "description": "The owner's question, in his words.",
            }
        },
        "required": ["question"],
    },
}


def camera_tool_allowed(authorized: bool, preview_open: bool) -> bool:
    """A frame can be taken only after the owner has allowed the camera."""
    return bool(authorized or preview_open)


class CameraDelivery:
    """Hold the fresh frame until the tool reply has finished.

    This model does not read an image placed inside the function response.
    The working image turn has to be sent after that reply ends, and only once.
    """

    def __init__(self):
        self.armed = False
        self.stopped = False

    def arm(self):
        if self.stopped:
            return
        self.armed = True

    def stop(self):
        self.stopped = True
        self.armed = False

    def resume(self):
        """A later question may look again after the owner stopped."""
        self.stopped = False

    def on_reply_finished(self) -> bool:
        if self.stopped or not self.armed:
            return False
        self.armed = False
        return True


def _plain(text: str) -> str:
    lowered = (text or "").lower().replace("'", "")
    return re.sub(r"[^a-z0-9 ]+", " ", lowered)


def _has(text: str, *phrases: str) -> bool:
    return any(phrase in text for phrase in phrases)


def decode_camera_jpeg(payload) -> bytes | None:
    """Accept one JPEG from the camera socket. Reject anything that is not a JPEG.

    The bytes are returned for the live turn and are not written anywhere.
    """
    data = payload
    if isinstance(payload, dict):
        data = payload.get("image", payload.get("data"))
    if isinstance(data, str):
        try:
            data = base64.b64decode(data, validate=True)
        except Exception:
            return None
    if isinstance(data, memoryview):
        data = bytes(data)
    if isinstance(data, bytearray):
        data = bytes(data)
    if not isinstance(data, (bytes,)):
        return None
    if len(data) < 32 or not data.startswith(b"\xff\xd8"):
        return None
    # Camera JPEGs can carry a short trailer after the end marker.
    if b"\xff\xd9" not in data[-2048:]:
        return None
    return data


class OutputGate:
    """Hide a premature answer only while a confirmed look is waiting for its frame.

    The hold ends when that frame is submitted, when the premature turn ends,
    or when the owner starts a normal utterance. It must not stay on.
    """

    def __init__(self):
        self.holding = False

    def on_intent(self):
        self.holding = True

    def on_submitted(self):
        self.holding = False

    def release(self):
        self.holding = False

    def allow(self) -> bool:
        return not self.holding

    def on_turn_complete(self):
        """A finished turn must not drop the hold before the frame or the timeout.

        Releasing here deletes the only answer and leaves the look silent.
        Normal speech never sets the hold, so it is unaffected.
        """
        return None

    def on_interrupted(self):
        return None


class VisionSession:
    def __init__(self):
        self.authorized = False
        self.preview_open = False
        self.looking = False
        self.frame_sent = False
        self.last_sent = 0.0
        self.generation = 0
        self.pending = 0
        self._signature = None

    def grant(self):
        self.authorized = True

    def set_preview(self, active: bool):
        self.preview_open = bool(active)
        if active:
            self.authorized = True

    def stop(self):
        self.preview_open = False
        self.looking = False
        self.frame_sent = False
        self.pending = 0
        self.generation += 1
        self._signature = None

    def begin_capture(self, now: float | None = None) -> dict:
        if not self.authorized:
            return {"generation": 0, "wait": 0.0}
        moment = time.monotonic() if now is None else now
        self.looking = True
        wait = 0.0
        if self.last_sent and moment - self.last_sent < MIN_GAP_SECONDS:
            wait = MIN_GAP_SECONDS - (moment - self.last_sent)
        self.generation += 1
        self.pending = self.generation
        self.frame_sent = False
        return {"generation": self.pending, "wait": wait}

    def accept(self, generation: int) -> bool:
        return bool(self.authorized and self.looking and generation and generation == self.pending)

    def mark_sent(self, now: float | None = None):
        self.frame_sent = True
        self.pending = 0
        self.last_sent = time.monotonic() if now is None else now

    def public_state(self) -> dict:
        if self.pending and self.looking:
            transmission = "sending"
        elif self.frame_sent and self.looking:
            transmission = "sent"
        else:
            transmission = "off"
        return {
            "camera": self.looking,
            "authorized": self.authorized,
            "transmission": transmission,
        }

    def interpret(self, text: str, new_utterance: bool = False) -> dict:
        if new_utterance:
            self._signature = None
        plain = " ".join(_plain(text).split())
        decision = self._decide(plain)
        signature = (decision["action"], decision["cause"])
        if decision["action"] == "ignore":
            return decision
        if signature == self._signature:
            return {"action": "ignore", "detail": "object", "cause": "repeat", "note": ""}
        self._signature = signature
        return decision

    def _decide(self, plain: str) -> dict:
        if not plain:
            return _ignore()
        if _stop(plain):
            return {"action": "stop", "detail": "object", "cause": "stop", "note": STOPPED}
        if _remember(plain):
            return {"action": "remember", "detail": "object", "cause": "remember", "note": ""}
        if _different(plain):
            return self._look("object", "different")
        if _again(plain):
            return self._look("object", "again")
        kind = _scene_request(
            plain,
            camera_active=self.authorized or self.preview_open,
            frame_ready=self.looking and self.frame_sent,
        )
        if kind == "read":
            return self._look("document", "read")
        if kind == "fresh":
            return self._look("object", "look")
        if kind == "follow":
            return {"action": "reuse", "detail": "object", "cause": "follow", "note": REUSE_FRAME}
        return _ignore()

    def _look(self, detail: str, cause: str) -> dict:
        if not self.authorized:
            return {"action": "authorize", "detail": detail, "cause": cause, "note": ""}
        return {"action": "capture", "detail": detail, "cause": cause, "note": WAITING}


def same_look(pending: int, action: str) -> bool:
    """A repeated transcript must not start a second capture for one look."""
    return bool(pending) and action in {"capture", "authorize", "reuse"}


def route_transcript(session, question: str, text: str, new_utterance: bool = False, awaiting_grant: bool = False) -> dict:
    """Decide what a speech fragment should do.

    call == "analyze" is the spoken path into the same function the ANALYZE
    button uses. A fragment of a look already in flight must not cancel it.
    """
    decision = session.interpret(text, new_utterance=new_utterance)
    action = decision["action"]
    result = {
        "action": action,
        "detail": decision.get("detail") or "object",
        "cause": decision.get("cause") or "none",
        "note": decision.get("note") or "",
        "call": None,
        "question": question or "",
        "cancel": False,
    }
    waiting = bool(session.pending or awaiting_grant)
    if action == "ignore":
        if waiting and (
            result["cause"] == "repeat"
            or not new_utterance
            or keeps_pending_look(question, text)
        ):
            if text and len(text) >= len(question or ""):
                result["question"] = text
            return result
        if new_utterance and waiting:
            result["question"] = ""
            result["cancel"] = True
        return result
    if action in {"stop", "remember"}:
        result["call"] = action
        return result
    if same_look(session.pending, action):
        result["question"] = text
        return result
    if action == "reuse":
        result["call"] = "reuse"
        result["question"] = text
        return result
    if action in {"authorize", "capture"}:
        result["call"] = "analyze"
        result["question"] = text
        return result
    return result


def _ignore() -> dict:
    return {"action": "ignore", "detail": "object", "cause": "none", "note": ""}


def _stop(text: str) -> bool:
    return _has(
        text,
        "stop looking",
        "stop the camera",
        "stop watching",
        "camera off",
        "close the camera",
        "close your eyes",
        "dont look",
        "do not look",
        "look away",
        "enough looking",
        "thats enough looking",
    )


def _remember(text: str) -> bool:
    return _has(
        text,
        "remember what you see",
        "remember what you saw",
        "remember this view",
        "remember what you are looking at",
        "remember what youre looking at",
    )


def _read(text: str) -> bool:
    if _has(
        text,
        "read this",
        "read that",
        "read my",
        "read the",
        "what does this say",
        "what does that say",
        "what does it say",
    ):
        return True
    return "homework" in text and _has(text, "read", "look", "what does")


def _different(text: str) -> bool:
    return _has(
        text,
        "other one",
        "other object",
        "other thing",
        "other hand",
        "different object",
        "different thing",
        "something else",
        "this instead",
        "that instead",
        "look at the other",
        "now look at",
    )


def _again(text: str) -> bool:
    return _has(text, "look again", "another look", "take another look", "look closer")


# Function words are ignored when deciding whether a later fragment
# belongs to a look that is already waiting for a frame.
_GLUE = frozenset({
    "a", "an", "the", "can", "could", "would", "you", "i", "me", "my", "to", "of",
    "and", "is", "it", "that", "this", "what", "whats", "do", "please", "jarvis",
    "hey", "right", "am", "im", "are", "be", "just", "uh", "um",
})
_PERCEIVE = frozenset({
    "see", "seeing", "look", "looking", "looks", "watch", "watching",
    "show", "showing", "hold", "holding", "camera", "view", "viewing",
})
_DEICTIC = frozenset({"this", "that", "these", "those", "here", "it"})
_NOW = frozenset({"now", "currently", "moment"})
_ASK = frozenset({"what", "whats", "describe", "identify", "tell"})
_PROPERTY = frozenset({
    "color", "colour", "shape", "round", "square", "text", "word", "letter",
    "number", "page",
})


def _content_words(text: str) -> set:
    return {word for word in _plain(text).split() if word and word not in _GLUE}


def _hear(text: str) -> str:
    """Fold a common mishearing without treating every 'sea' as vision."""
    if "can you sea" in text or "could you sea" in text:
        return text.replace("sea", "see")
    return text


def _scene_request(text: str, camera_active: bool, frame_ready: bool) -> str:
    """Classify a transcript from its words and whether the camera is already on.

    Returns fresh (take a frame), follow (ask about the frame just sent),
    read, or none. Stop and remember are handled before this.
    """
    plain = _hear(text)
    if _has(plain, "what time", "weather", "your name"):
        return "none"
    if _read(plain):
        return "read"
    if _has(plain, "see you", "see ya", "looking forward", "look forward", "watch out", "show up", "show off"):
        if not _has(plain, "camera", "holding", "right now"):
            return "none"
    words = set(plain.split())
    perceive = bool(words & _PERCEIVE)
    deictic = bool(words & _DEICTIC)
    now = bool(words & _NOW)
    asked = bool(words & _ASK) or _has(plain, "can you", "could you", "would you") or plain.startswith("look ") or plain.startswith("show ")
    about_property = bool(words & _PROPERTY) or "homework" in words
    fresh = False
    if "holding" in words or "camera" in words:
        fresh = True
    if now and perceive:
        fresh = True
    if asked and perceive:
        fresh = True
    if "look" in words and ("at" in words or deictic):
        fresh = True
    if camera_active and perceive and (deictic or now or asked):
        fresh = True
    if about_property and deictic and not fresh:
        return "follow" if frame_ready else "fresh"
    if fresh:
        return "fresh"
    return "none"


def keeps_pending_look(previous: str, text: str) -> bool:
    """True when this transcript is still the look in flight, not a new topic."""
    words = _plain(text).split()
    if len(words) < 4:
        return True
    content = _content_words(text)
    if not content:
        return True
    return bool(content & _content_words(previous))


