# Tagged dialogue

## Live GUI

Run `start_dialogue_gui.ps1` from the project root, or run
`python code_parsing_commands/dialogue_web.py --open`. The local page opens
at `http://127.0.0.1:8765`. Send a message in the conversation panel:
ARGUS sends it to Groq, shows the spoken reply, and automatically plays the
validated dialogue. Follow-up messages include the recent conversation as
context. **New conversation** clears that context and loads the 20 most recent
saved memory notes. Those notes, with timestamps in the computer's local time,
are sent to Groq with each request in that conversation. The page also shows the current event,
emotion, text, progress, and full event timeline. You can edit a tagged reply
or open a text file, preview it, play it, and request a stop after the current
event.
Actions in this GUI are simulations only; they do not move the robot. Memory
events use the same `memory.jsonl` sink as the command-line runner.

## Groq brain

Install the Python dependency with `python -m pip install -r requirements.txt`
using the same Python interpreter that runs the project.

Set `GROQ_API_KEY` in your environment or in a project-root `.env` file as
`GROQ_API_KEY=...`. The environment variable takes precedence; `.env` is
ignored by Git and should not be shared. The system message is loaded from
`code_ai/dialogue_system_prompt.txt` on every request.

In the GUI, type a message and press **Send to ARGUS**. The model's full
tagged response appears in the dialogue editor and event timeline, while the
spoken reply appears in the conversation. Playback starts automatically and
actions are simulated.

The command-line runner can generate and parse the model response directly:

```powershell
& $pythonExe code_parsing_commands/speaking.py --prompt "What is a large language model?" --preview
& $pythonExe code_parsing_commands/speaking.py --prompt "What is a large language model?" --demo-actions
```

`code_ai/brain.py` sends the user message to Groq's `openai/gpt-oss-120b`
with `reasoning_effort="low"`. It collects the streamed text, validates the
tagged result, and returns that text to the existing dialogue parser. The
model response is the source of speech, action, and memory events in these
flows.

## Tag format

Use three kinds of tags:

```text
<curious>What is that?</curious>
<calm>I will look</calm>
<action>look left</action>
<calm>over there.</calm>
<memory>The user asked about the object.</memory>
```

`parse_events(text)` in `dialogue_parser.py` returns events in source order:

```python
[
    {"type": "speech", "text": "What is that?", "emotion": "curious"},
    {"type": "speech", "text": "I will look", "emotion": "calm"},
    {"type": "action", "name": "look left"},
    {"type": "speech", "text": "over there.", "emotion": "calm"},
    {"type": "memory", "text": "The user asked about the object."},
]
```

`speaking.py` waits for each speech passage to finish before handling the next
event. It calls the matching function in `ACTION_HANDLERS` when it reaches an
action. Register robot functions there before running real actions. It writes
memory events as JSON lines to `memory.jsonl` by default. The location can be
changed with `--memory-file` or the `memory_file` argument to `run_dialogue`.
The value `<memory>none</memory>` is not stored.

Fixed actions (`look left`, `look right`, `look up`, `look down`,
`turn left`, `turn right`) call handlers with no arguments. Movement tags
use `<action>move forward 3 steps</action>` or
`<action>move back 1 step</action>`; their handlers are registered as
`move forward` or `move back` and receive an integer from 1 to 5.
Unsupported actions are rejected before speaking starts.

From the project root:

```powershell
python code_parsing_commands/speaking.py --file code_parsing_commands/text_input/tagged_dialogue_example.txt --preview
python code_parsing_commands/speaking.py --file code_parsing_commands/text_input/tagged_dialogue_example.txt --demo-actions
python code_parsing_commands/speaking.py --file code_parsing_commands/text_input/llm_action_test.txt --preview
python code_parsing_commands/speaking.py --file code_parsing_commands/text_input/movement_action_test.txt --preview
```

`--preview` only shows parsed events. `--demo-actions` prints action names
in sequence for testing; it does not control hardware. The parser also accepts
the older bare action tags such as `<turn_left>` and optional backslashes
before angle brackets, such as `\<calm>`.
The `llm_action_test.txt` sample uses action names with spaces and includes
one memory event after the final speech passage. Runtime actions are limited
to the names and step ranges described above. The system prompt for generating
this format is in `code_ai/dialogue_system_prompt.txt`.
