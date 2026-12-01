"""Run tagged dialogue with ordered speech, action, and memory handling.

Register real robot functions in ACTION_HANDLERS before running action tags.
Use --demo-actions to print action events while testing without hardware.
"""
###### removes actions from spoken dialogue and executes them in order
import argparse
import json
from pathlib import Path
import re
import sys

if __package__ in (None, ""): ### 
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from code_parsing_commands.dialogue_parser import parse_events
from code_parsing_commands.memory_store import DEFAULT_MEMORY_FILE, append_memory, read_memories
from code_speaking.speak import EMOTION_PRESETS, speak_dialogue


# Fixed actions take no arguments. Move handlers receive an integer step count.
# Example: "move forward": lambda steps: robot.move_forward(steps).
ACTION_HANDLERS = {}
ALLOWED_ACTIONS = frozenset({
    "look left", "look right", "look up", "look down",
    "turn left", "turn right", "move forward", "move back",
})
MOVE_ACTION = re.compile(r"move (forward|back) ([1-5]) steps?")
DEFAULT_DIALOGUE_FILE = Path(__file__).parent / "text_input" / "llm_action_test.txt"


def decode_action(name, allowed_actions=ALLOWED_ACTIONS): 
    """Return (handler key, step count), validating the action first."""
    if name in allowed_actions and name not in ("move forward", "move back"):
        return name, None
    match = MOVE_ACTION.fullmatch(name)
    if match:
        key = f"move {match.group(1)}"
        if key in allowed_actions:
            return key, int(match.group(2))
    raise ValueError(f"Action is not allowed: {name}")


def run_dialogue(
    text, *, action_handlers=None, memory_file=DEFAULT_MEMORY_FILE,
    allowed_actions=ALLOWED_ACTIONS, on_event_start=None, on_event_end=None,
):
    """Speak dialogue and dispatch actions/memories at their tagged positions."""
    handlers = ACTION_HANDLERS if action_handlers is None else action_handlers
    events = parse_events(text, emotions=EMOTION_PRESETS)
    decoded = {
        event["name"]: decode_action(event["name"], allowed_actions)
        for event in events
        if event["type"] == "action"
    }
    missing = {
        key for key, steps in decoded.values() if key not in handlers
    }
    if missing:
        raise ValueError(
            "No action handler registered for: " + ", ".join(sorted(missing))
        )

    def activate(name):
        key, steps = decoded[name]
        if steps is None:
            handlers[key]()
        else:
            handlers[key](steps)

    def remember(content):
        if content.strip().lower() != "none":
            append_memory(content, memory_file)

    return speak_dialogue(
        text,
        on_action=activate,
        on_memory=remember,
        on_event_start=on_event_start,
        on_event_end=on_event_end,
    )


if __name__ == "__main__": ### testing stuff left over from pre move to laptop only 
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", type=Path, help="Read tagged dialogue from a file")
    source.add_argument("--prompt", help="Generate tagged dialogue from a user prompt with Groq")
    parser.add_argument("--memory-file", type=Path, default=DEFAULT_MEMORY_FILE)
    parser.add_argument("--preview", action="store_true", help="Show parsed events only")
    parser.add_argument(
        "--demo-actions", action="store_true",
        help="Print action events instead of controlling hardware",
    )
    args = parser.parse_args()
    if args.prompt is not None:
        from code_ai.brain import generate_dialogue
        dialogue = generate_dialogue(args.prompt, memories=read_memories(args.memory_file))
    else:
        dialogue_file = args.file or DEFAULT_DIALOGUE_FILE
        dialogue = dialogue_file.read_text(encoding="utf-8")
    if args.preview:
        print(json.dumps(parse_events(dialogue, emotions=EMOTION_PRESETS), indent=2))
    else:
        handlers = ACTION_HANDLERS
        if args.demo_actions:
            keys = {
                decode_action(event["name"])[0]
                for event in parse_events(dialogue, emotions=EMOTION_PRESETS)
                if event["type"] == "action"
            }

            def demo_handler(action):
                def show(steps=None):
                    suffix = f" {steps} step{'s' if steps != 1 else ''}" if steps else ""
                    print(f"ACTION: {action}{suffix}", flush=True)
                return show

            handlers = {
                key: demo_handler(key) for key in keys
            }
        run_dialogue(dialogue, action_handlers=handlers, memory_file=args.memory_file)
