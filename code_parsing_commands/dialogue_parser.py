"""Turn tagged dialogue into speech, action, and memory events in source order.

Example:
    <calm>Hello <action>turn_left</action> there.</calm>
    <memory>The user likes robots.</memory>

Escaped tags such as \\<calm> are accepted too. Bare action tags such as
<drive_forward> remain supported for older dialogue files.
"""


### handles the emotion action and memory tags in dialogue text returning a list of events in order of when it happened.
import re


DEFAULT_EMOTIONS = frozenset({
    "normal", "happy", "excited", "angry", "confused", "sad", "calm",
    "curious", "serious", "hopeful",
})
TAG = re.compile(r"\\?<(/?)([a-z][a-z0-9_]*)\\?>", re.IGNORECASE)


def parse_events(
    text, default_emotion="normal", emotions=DEFAULT_EMOTIONS, *,
    require_emotion_tags=False,
):
    """Return ordered dictionaries: speech, action, or memory.

    Speech events have type/text/emotion. Action events have type/name.
    Memory events have type/text. Actions and memories are not spoken.
    """
    if default_emotion not in emotions:
        raise ValueError(f"Unknown default emotion: {default_emotion}")

    events = []
    active_emotion = None
    captured_type = None
    capture_start = 0
    position = 0

    def add_speech(chunk):
        chunk = chunk.strip()
        if chunk:
            if require_emotion_tags and active_emotion is None:
                raise ValueError("Speech outside an emotion tag")
            events.append({
                "type": "speech",
                "text": chunk,
                "emotion": active_emotion or default_emotion,
            })

    for match in TAG.finditer(text):
        closing, name = match.group(1), match.group(2).lower()

        if captured_type is not None:
            if closing and name == captured_type:
                content = text[capture_start:match.start()].strip()
                if not content:
                    raise ValueError(f"<{captured_type}> cannot be empty")
                key = "name" if captured_type == "action" else "text"
                events.append({"type": captured_type, key: content})
                captured_type = None
                position = match.end()
            continue

        add_speech(text[position:match.start()])
        position = match.end()

        if name in ("action", "memory"):
            if closing:
                raise ValueError(f"Unexpected closing tag: </{name}>")
            captured_type = name
            capture_start = match.end()
        elif name in emotions:
            if closing:
                if active_emotion != name:
                    raise ValueError(f"Unexpected closing tag: </{name}>")
                active_emotion = None
            else:
                if active_emotion is not None:
                    raise ValueError("Emotion tags cannot be nested")
                active_emotion = name
        elif closing:
            raise ValueError(f"Unexpected closing tag: </{name}>")
        else:
            # Existing dialogue files use bare tags such as <turn_left>.
            events.append({"type": "action", "name": name})

    if captured_type is not None:
        raise ValueError(f"Missing closing tag: </{captured_type}>")
    if active_emotion is not None:
        raise ValueError(f"Missing closing tag: </{active_emotion}>")
    add_speech(text[position:])
    return events
