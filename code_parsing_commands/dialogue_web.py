"""Local browser monitor for tagged dialogue and simulated actions.

Run from the project root:
    python code_parsing_commands/dialogue_web.py
Then open http://127.0.0.1:8765 in a browser.
"""

import argparse
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit
import webbrowser

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from code_parsing_commands.dialogue_parser import parse_events
from code_parsing_commands.memory_store import DEFAULT_MEMORY_FILE, read_memories
from code_ai.brain import generate_dialogue
from code_vision.person_memory import remember_person
from code_parsing_commands.speaking import (
    ALLOWED_ACTIONS,
    DEFAULT_DIALOGUE_FILE,
    decode_action,
    run_dialogue,
)
from code_speaking.speak import EMOTION_PRESETS


HTML_FILE = Path(__file__).with_name("dialogue_web.html")
VISION_SCRIPT = Path(__file__).resolve().parent.parent / "code_vision" / "vision.py"
VISION_STATE_FILE = Path(__file__).resolve().parent.parent / "code_vision" / "latest_scene.json"


def capture_scene_for_message(camera=0):
    """Capture one fresh scene, closing the camera before the LLM request."""
    try:
        VISION_STATE_FILE.unlink(missing_ok=True)
        command = [
            sys.executable,
            str(VISION_SCRIPT),
            "--camera", str(camera),
            "--once",
            "--no-preview",
            "--quiet",
        ]
        options = {}
        if sys.platform == "win32":
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=20,
            **options,
        )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            return False, detail[-1] if detail else "Vision capture failed"
        return True, "Fresh scene captured for this message"
    except subprocess.TimeoutExpired:
        VISION_STATE_FILE.unlink(missing_ok=True)
        return False, "Vision capture timed out; continuing without camera context"
    except OSError as error:
        VISION_STATE_FILE.unlink(missing_ok=True)
        return False, f"Vision capture unavailable: {error}"


class PlaybackStopped(Exception):
    """Stop requested between dialogue events."""


def preview_events(text):
    """Parse all events and reject unsupported actions before playback."""
    events = parse_events(text, emotions=EMOTION_PRESETS)
    for event in events:
        if event["type"] == "action":
            decode_action(event["name"])
    return events


class Monitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.stop_requested = threading.Event()
        self.history = []
        self.session_memories = None
        self.camera = 0
        self.state = {
            "status": "ready",
            "events": [],
            "current_index": None,
            "completed": 0,
            "message": "Load dialogue and press Preview.",
            "memory_file": str(DEFAULT_MEMORY_FILE),
            "messages": [],
            "dialogue_text": "",
            "vision_status": "Vision will capture when a message is sent",
            "person_result": None,
        }

    def snapshot(self):
        with self.lock:
            return deepcopy(self.state)

    def preview(self, text):
        events = preview_events(text)
        with self.lock:
            if self.state["status"] in ("generating", "playing", "stopping"):
                raise RuntimeError("ARGUS is busy")
            self.state.update({
                "status": "ready",
                "events": [{**event, "state": "waiting"} for event in events],
                "current_index": None,
                "completed": 0,
                "message": f"{len(events)} events ready",
                "dialogue_text": text,
            })
        return self.snapshot()

    def start(self, text):
        events = preview_events(text)
        if not events:
            raise ValueError("Dialogue is empty")
        with self.lock:
            if self.state["status"] in ("generating", "playing", "stopping"):
                raise RuntimeError("ARGUS is busy")
            self.stop_requested.clear()
            self.state.update({
                "status": "playing",
                "events": [{**event, "state": "waiting"} for event in events],
                "current_index": None,
                "completed": 0,
                "message": "Starting dialogue",
                "dialogue_text": text,
            })
        threading.Thread(target=self._run, args=(text,), daemon=True).start()
        return self.snapshot()

    def stop(self):
        with self.lock:
            if self.state["status"] in ("generating", "playing"):
                self.stop_requested.set()
                self.state["status"] = "stopping"
                self.state["message"] = "Stopping after the current request or event"
        return self.snapshot()

    def chat(self, user_text, *, vision_on_message=True):
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError("Message cannot be empty")
        if len(user_text) > 4000:
            raise ValueError("Message is too long (maximum 4000 characters)")
        user_text = user_text.strip()
        fresh_memories = read_memories() if self.session_memories is None else None
        with self.lock:
            if self.state["status"] in ("generating", "playing", "stopping"):
                raise RuntimeError("ARGUS is busy")
            self.stop_requested.clear()
            if self.session_memories is None:
                self.session_memories = fresh_memories
            previous = self.history.copy()
            memories = self.session_memories.copy()
            self.state["messages"].append({"role": "user", "text": user_text})
            self.state.update({
                "status": "generating",
                "events": [],
                "current_index": None,
                "completed": 0,
                "message": "Waiting for Groq",
                "dialogue_text": "",
                "person_result": None,
            })
        threading.Thread(
            target=self._generate_and_run,
            args=(user_text, previous, memories, vision_on_message),
            daemon=True,
        ).start()
        return self.snapshot()

    def reset_chat(self):
        with self.lock:
            if self.state["status"] in ("generating", "playing", "stopping"):
                raise RuntimeError("ARGUS is busy")
            self.history.clear()
            self.session_memories = None
            self.state.update({
                "status": "ready",
                "events": [],
                "current_index": None,
                "completed": 0,
                "message": "New conversation",
                "messages": [],
                "dialogue_text": "",
                "person_result": None,
            })
        return self.snapshot()

    def _remember_person(self, name, info, *, camera_enabled=True):
        if self.stop_requested.is_set():
            result = {'status': 'error', 'error': 'Stopped before person enrollment'}
        elif not camera_enabled:
            result = {'status': 'error', 'error': 'Enable camera capture to remember a visible person'}
        else:
            with self.lock:
                self.state['message'] = 'Remembering the visible person'
            result = remember_person(name, info, camera=self.camera)
        with self.lock:
            self.state['person_result'] = result
        return result

    def _generate_and_run(self, user_text, previous, memories, vision_on_message):
        try:
            if vision_on_message:
                captured, vision_status = capture_scene_for_message(self.camera)
            else:
                VISION_STATE_FILE.unlink(missing_ok=True)
                captured, vision_status = False, "Vision disabled for this message"
            with self.lock:
                self.state["vision_status"] = vision_status
                self.state["message"] = (
                    "Fresh scene captured; waiting for Groq"
                    if captured else "Waiting for Groq without camera context"
                )
            if self.stop_requested.is_set():
                raise PlaybackStopped()
            dialogue = generate_dialogue(
                user_text, history=previous, memories=memories,
                remember_person_handler=lambda name, info: self._remember_person(
                    name, info, camera_enabled=vision_on_message,
                ),
            )
            events = preview_events(dialogue)
            spoken = "\n\n".join(
                event["text"] for event in events if event["type"] == "speech"
            )
            with self.lock:
                if self.stop_requested.is_set():
                    raise PlaybackStopped()
                self.history.extend([
                    {"role": "user", "content": user_text},
                    {"role": "assistant", "content": dialogue},
                ])
                self.history = self.history[-12:]
                self.state["messages"].append({
                    "role": "assistant", "text": spoken
                })
                self.state.update({
                    "status": "playing",
                    "events": [{**event, "state": "waiting"} for event in events],
                    "current_index": None,
                    "completed": 0,
                    "message": "ARGUS is replying",
                    "dialogue_text": dialogue,
                })
        except PlaybackStopped:
            with self.lock:
                self.state["status"] = "stopped"
                self.state["message"] = "Stopped before playback"
            return
        except Exception as error:
            with self.lock:
                self.state["status"] = "error"
                self.state["message"] = f"Groq reply failed: {error}"
            return
        self._run(dialogue)

    def _event_start(self, index, event):
        with self.lock:
            if self.stop_requested.is_set():
                raise PlaybackStopped()
            self.state["current_index"] = index
            self.state["events"][index]["state"] = "now"
            self.state["status"] = "playing"
            if event["type"] == "speech":
                self.state["message"] = f"Speaking ({event['emotion']})"
            elif event["type"] == "action":
                self.state["message"] = f"Simulating action: {event['name']}"
            else:
                self.state["message"] = "Saving memory"

    def _event_end(self, index, event):
        if event["type"] == "memory":
            time.sleep(0.55)
        with self.lock:
            self.state["events"][index]["state"] = "done"
            self.state["completed"] = index + 1

    def _run(self, text):
        def demo_action(*_args):
            time.sleep(0.65)

        handlers = {name: demo_action for name in ALLOWED_ACTIONS}
        try:
            run_dialogue(
                text,
                action_handlers=handlers,
                memory_file=DEFAULT_MEMORY_FILE,
                on_event_start=self._event_start,
                on_event_end=self._event_end,
            )
        except PlaybackStopped:
            with self.lock:
                self.state["status"] = "stopped"
                self.state["message"] = "Stopped before the next event"
        except Exception as error:
            with self.lock:
                self.state["status"] = "error"
                self.state["message"] = str(error)
        else:
            with self.lock:
                self.state["status"] = "finished"
                self.state["message"] = "All events completed"


class Handler(BaseHTTPRequestHandler):
    monitor = Monitor()

    def log_message(self, _format, *_args):
        pass

    def send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route == "/":
            payload = HTML_FILE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        elif route == "/api/state":
            self.send_json(self.monitor.snapshot())
        elif route == "/api/sample":
            self.send_json({
                "text": DEFAULT_DIALOGUE_FILE.read_text(encoding="utf-8"),
                "name": DEFAULT_DIALOGUE_FILE.name,
            })
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self):
        route = urlsplit(self.path).path
        if route == "/api/stop":
            self.send_json(self.monitor.stop())
            return
        if route == "/api/reset":
            try:
                self.send_json(self.monitor.reset_chat())
            except RuntimeError as error:
                self.send_json({"error": str(error)}, 409)
            return
        if route not in ("/api/preview", "/api/start", "/api/generate", "/api/chat"):
            self.send_json({"error": "Not found"}, 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 1_000_000:
                raise ValueError("Dialogue must be between 1 byte and 1 MB")
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Expected JSON input")
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("Expected a JSON object")
            if route == "/api/chat":
                vision_on_message = body.get("vision_on_message", True)
                if not isinstance(vision_on_message, bool):
                    raise ValueError("vision_on_message must be true or false")
                result = self.monitor.chat(
                    body.get("message"), vision_on_message=vision_on_message
                )
            elif route == "/api/generate":
                if self.monitor.snapshot()["status"] in ("generating", "playing", "stopping"):
                    raise RuntimeError("ARGUS is busy")
                prompt = body.get("prompt")
                text = generate_dialogue(prompt)
                result = {"text": text, "state": self.monitor.preview(text)}
            else:
                text = body.get("text")
                if not isinstance(text, str):
                    raise ValueError("Expected a text string")
                result = (
                    self.monitor.preview(text)
                    if route == "/api/preview"
                    else self.monitor.start(text)
                )
        except (ValueError, UnicodeError, json.JSONDecodeError) as error:
            self.send_json({"error": str(error)}, 400)
        except RuntimeError as error:
            self.send_json({"error": str(error)}, 409)
        except Exception as error:
            self.send_json({"error": f"Generation failed: {error}"}, 502)
        else:
            self.send_json(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true", help="Open the GUI in a browser")
    parser.add_argument("--camera", type=int, default=0, help="Camera used for message-time vision")
    args = parser.parse_args()
    Handler.monitor.camera = args.camera
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"ARGUS dialogue GUI: {url}", flush=True)
    if args.open:
        threading.Timer(0.3, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
