"""Speak text with eSpeak NG and optional emotion-like voice presets.

Examples:
    py speak.py --emotion happy "Good morning!"
    py speak.py --emotion calm --file message.txt
    Get-Content message.txt | py speak.py --stdin
    py speak.py --list-emotions
    py speak.py --list-voices
    py speak.py --file dialogue.txt   # emotion-only dialogue

Dialogue files can use <happy>...</happy> and other preset tags. Use
code_parsing_commands/speaking.py for action and memory tags.

Presets adjust speed, pitch, pitch range, volume, and word gap.
They approximate emotion; eSpeak NG has no built-in emotion setting.
"""

import argparse
from pathlib import Path
import subprocess
import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from code_parsing_commands.dialogue_parser import TAG, parse_events


# Executable, or the full path to espeak-ng.exe.
ESPEAK = "espeak-ng"
TEXT = "Hello. This is a test of eSpeak N G."
EMOTION = "normal"          # default preset

# Voice. Use --list-voices to see installed voice names.
VOICE = "en-us"
VARIANT = None              # e.g. "m1", "f2", or "whisper"
DATA_PATH = None            # directory containing espeak-ng-data
LOAD_VOICE = False          # load VOICE from a file in the current directory

# Normal voice controls. Presets override only these five values.
SPEED = 175                # approximate words per minute
VOLUME = 100               # 0-200
PITCH = 30                 # 0-99
PITCH_RANGE = 50           # 0-99; amount of pitch variation
WORD_GAP = 1               # units of about 10 ms at default speed

EMOTION_PRESETS = {
    "normal": {},
    "happy": {"speed": 190, "volume": 110, "pitch": 55, "pitch_range": 70, "word_gap": 1},
    "excited": {"speed": 215, "volume": 130, "pitch": 65, "pitch_range": 80, "word_gap": 0},
    "angry": {"speed": 195, "volume": 140, "pitch": 35, "pitch_range": 35, "word_gap": 0},
    "confused": {"speed": 155, "volume": 100, "pitch": 50, "pitch_range": 75, "word_gap": 2},
    "sad": {"speed": 135, "volume": 80, "pitch": 35, "pitch_range": 25, "word_gap": 2},
    "calm": {"speed": 150, "volume": 90, "pitch": 45, "pitch_range": 30, "word_gap": 2},
    "curious": {"speed": 170, "volume": 105, "pitch": 55, "pitch_range": 75, "word_gap": 1},
    "serious": {"speed": 150, "volume": 100, "pitch": 35, "pitch_range": 30, "word_gap": 1},
    "hopeful": {"speed": 165, "volume": 105, "pitch": 55, "pitch_range": 60, "word_gap": 1},
}

# Text and pronunciation.
CAPITALS = 0               # 0=normal, 1=sound, 2=say "capitals", >2=pitch increase
LINE_LENGTH = 0            # 0 disables short-line clause breaks
PUNCTUATION = None         # None=normal, ""=all, ".,?"=selected characters
SSML = False               # interpret supported SSML/XML tags
SSML_BREAK = None          # SSML break-time percentage; None uses default 100
NO_FINAL_PAUSE = False
ENCODING = 1               # 1=UTF-8, 2=8-bit, 4=16-bit
DETERMINISTIC = False      # deterministic random mode (-D)

# Audio output.
DEVICE = None              # None=default device
WAV_FILE = None            # None=play; tagged dialogue saves numbered WAV files
SPLIT_MINUTES = None       # split WAV output; requires WAV_FILE
WAV_STDOUT = False         # return WAV bytes in CompletedProcess.stdout

# Debug / phoneme output.
QUIET = False
SHOW_PHONEMES = False      # eSpeak phoneme notation (-x)
SHOW_IPA = False           # IPA notation (--ipa)
IPA_STYLE = None           # None=default; 1=ties, 2=ZWJ, 3=underscores
SHOW_MBROLA = False        # mbrola .pho output (--pho)
TRACE = False              # translation trace (-X)
PHONEME_OUTPUT = None      # output file for phonemes (--phonout)
PHONEME_SEPARATOR = None   # one character for -x/--ipa output (--sep)
PHONEME_TIE = None         # one character joining multi-letter phonemes (--tie)


def build_command(text=None, emotion=None, *, input_file=None, use_stdin=False):
    """Build an eSpeak NG command without playing audio."""
    emotion = EMOTION if emotion is None else emotion
    if emotion not in EMOTION_PRESETS:
        raise ValueError(
            f"Unknown emotion {emotion!r}. Choose from: {', '.join(EMOTION_PRESETS)}"
        )
    if SPLIT_MINUTES is not None and WAV_FILE is None:
        raise ValueError("SPLIT_MINUTES requires WAV_FILE")
    if WAV_STDOUT and WAV_FILE is not None:
        raise ValueError("WAV_STDOUT and WAV_FILE cannot be used together")
    if sum(value is not None for value in (text, input_file)) + use_stdin != 1:
        raise ValueError("Supply exactly one of text, input_file, or use_stdin")

    controls = {
        "speed": SPEED,
        "volume": VOLUME,
        "pitch": PITCH,
        "pitch_range": PITCH_RANGE,
        "word_gap": WORD_GAP,
    }
    controls.update(EMOTION_PRESETS[emotion])
    voice = VOICE + (f"+{VARIANT}" if VARIANT else "")
    cmd = [ESPEAK, "-v", voice]
    for flag, value in (
        ("-s", controls["speed"]),
        ("-a", controls["volume"]),
        ("-p", controls["pitch"]),
        ("-P", controls["pitch_range"]),
        ("-g", controls["word_gap"]),
        ("-k", CAPITALS),
        ("-l", LINE_LENGTH),
        ("-b", ENCODING),
    ):
        cmd.extend((flag, str(value)))

    if DATA_PATH is not None:
        cmd.append(f"--path={DATA_PATH}")
    if LOAD_VOICE:
        cmd.append("--load")
    if PUNCTUATION is not None:
        cmd.append("--punct" if PUNCTUATION == "" else f"--punct={PUNCTUATION}")
    if SSML:
        cmd.append("-m")
    if SSML_BREAK is not None:
        cmd.append(f"--ssml-break={SSML_BREAK}")
    if NO_FINAL_PAUSE:
        cmd.append("-z")
    if DETERMINISTIC:
        cmd.append("-D")
    if DEVICE is not None:
        cmd.extend(("-d", DEVICE))
    if WAV_FILE is not None:
        cmd.extend(("-w", WAV_FILE))
    if SPLIT_MINUTES is not None:
        cmd.append(f"--split={SPLIT_MINUTES}")
    if WAV_STDOUT:
        cmd.append("--stdout")
    if QUIET:
        cmd.append("-q")
    if SHOW_PHONEMES:
        cmd.append("-x")
    if SHOW_IPA:
        cmd.append("--ipa" if IPA_STYLE is None else f"--ipa={IPA_STYLE}")
    if SHOW_MBROLA:
        cmd.append("--pho")
    if TRACE:
        cmd.append("-X")
    if PHONEME_OUTPUT is not None:
        cmd.append(f"--phonout={PHONEME_OUTPUT}")
    if PHONEME_SEPARATOR is not None:
        cmd.append(f"--sep={PHONEME_SEPARATOR}")
    if PHONEME_TIE is not None:
        cmd.append(f"--tie={PHONEME_TIE}")
    if input_file is not None:
        cmd.extend(("-f", str(input_file)))
    elif use_stdin:
        cmd.append("--stdin")
    else:
        cmd.append(text)
    return cmd


def parse_dialogue(text, default_emotion=None):
    """Return speech-only (emotion, passage) pairs for older callers."""
    events = parse_events(
        text, EMOTION if default_emotion is None else default_emotion, EMOTION_PRESETS
    )
    if any(event["type"] != "speech" for event in events):
        raise ValueError("Use parse_events for dialogue with actions or memories")
    return [(event["emotion"], event["text"]) for event in events]


def is_tagged_dialogue(text):
    """Check whether text contains a dialogue directive."""
    return any(
        not match.group(1)
        and match.group(2).lower() in (
            *EMOTION_PRESETS, "action", "memory", "drive_forward", "turn_left", "stop"
        )
        for match in TAG.finditer(text)
    )


def speak_dialogue(
    text, default_emotion=None, *, on_action=None, on_memory=None,
    on_event_start=None, on_event_end=None,
):
    """Process tagged events in order, calling handlers at their exact position."""
    if WAV_STDOUT:
        raise ValueError("WAV_STDOUT cannot be used with tagged dialogue")
    if SPLIT_MINUTES is not None and WAV_FILE is not None:
        raise ValueError("SPLIT_MINUTES cannot be used with tagged dialogue")
    events = parse_events(
        text, EMOTION if default_emotion is None else default_emotion, EMOTION_PRESETS
    )
    if any(event["type"] == "action" for event in events) and on_action is None:
        raise ValueError("Action tags require an on_action handler")
    if any(event["type"] == "memory" for event in events) and on_memory is None:
        raise ValueError("Memory tags require an on_memory handler")
    results = []
    speech_index = 0
    for index, event in enumerate(events):
        if on_event_start is not None:
            on_event_start(index, event)
        if event["type"] == "action":
            on_action(event["name"])
        elif event["type"] == "memory":
            on_memory(event["text"])
        else:
            speech_index += 1
            command = build_command(event["text"], event["emotion"])
            if WAV_FILE is not None:
                output = Path(WAV_FILE)
                numbered = output.with_name(
                    f"{output.stem}_{speech_index:02d}{output.suffix}"
                )
                command[command.index("-w") + 1] = str(numbered)
            results.append(subprocess.run(command, check=True))
        if on_event_end is not None:
            on_event_end(index, event)
    return results


def speak(
    text=None, emotion=None, *, input_file=None, use_stdin=False,
    on_action=None, on_memory=None,
):
    """Speak text, or a tagged dialogue when text contains emotion tags."""
    if text is not None and is_tagged_dialogue(text):
        return speak_dialogue(
            text, emotion, on_action=on_action, on_memory=on_memory
        )
    return subprocess.run(
        build_command(text, emotion, input_file=input_file, use_stdin=use_stdin),
        check=True,
        stdout=subprocess.PIPE if WAV_STDOUT else None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("text", nargs="*", help="Text to speak; defaults to TEXT above")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--file", help="Read text from a file")
    source.add_argument("--stdin", action="store_true", help="Read all text from stdin")
    parser.add_argument("--emotion", choices=EMOTION_PRESETS, default=EMOTION)
    parser.add_argument("--list-emotions", action="store_true")
    parser.add_argument("--list-voices", action="store_true")
    args = parser.parse_args()

    if args.list_emotions:
        print("\n".join(EMOTION_PRESETS))
    elif args.list_voices:
        subprocess.run([ESPEAK, "--voices"], check=True)
    else:
        if args.text and (args.file or args.stdin):
            parser.error("positional text cannot be combined with --file or --stdin")
        if args.file:
            content = Path(args.file).read_text(encoding="utf-8")
            speak(content, args.emotion)
        elif args.stdin:
            speak(sys.stdin.read(), args.emotion)
        else:
            speak(" ".join(args.text) if args.text else TEXT, args.emotion)
