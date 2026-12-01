"""Local JSONL sink for memory events."""

from collections import deque
from datetime import datetime
import json
from pathlib import Path


DEFAULT_MEMORY_FILE = Path(__file__).with_name("memory.jsonl")

### change mem
def append_memory(text, path=DEFAULT_MEMORY_FILE):
    """Append one memory event and return its destination path."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "text": text.strip(),
    }
    with destination.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    return destination


#(returns list of recent memories)
def read_memories(path=DEFAULT_MEMORY_FILE, *, limit=20):
    """Read recent useful notes, converting stored timestamps to local time."""
    if limit < 1:
        return []
    source = Path(path)
    if not source.is_file():
        return []
    recent = deque(maxlen=limit)
    with source.open("r", encoding="utf-8") as stream:
        for line in stream:
            try:
                record = json.loads(line)
                value = record["text"]
                timestamp = datetime.fromisoformat(record["created_at"])
                if not isinstance(value, str) or not value.strip():
                    continue
                if value.strip().lower() == "none":
                    continue
                recent.append({
                    "created_at": timestamp.astimezone().isoformat(timespec="seconds"),
                    "text": value.strip()[:200],
                })
            except (ValueError, TypeError, KeyError, AttributeError):
                continue
    return list(recent)
