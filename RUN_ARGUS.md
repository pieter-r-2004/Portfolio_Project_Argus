# Run ARGUS on this PC

First build the launcher once with `python build_exe.py` (Windows only; it uses
the .NET compiler that ships with Windows). Then double-click **ARGUS.exe** in
this folder. It starts Python directly, which runs
the existing conversation server and opens the interface in your default browser.
The small Python control window has **Open conversation** and **Quit ARGUS** buttons.
Closing that control window stops the server. Opening the EXE again reuses a running
instance. Closing only the browser keeps ARGUS running.

Keep the EXE in this project folder, beside `start_argus.py`. This is a launcher
for this PC, so it uses the installed Python, Python requirements, eSpeak NG,
project `.env`, models, and memory files. It does not bundle those files or your API key.
It never runs a PowerShell script, ESP32 firmware, or physical movement code.
Action tags remain supported and simulated. Camera capture runs only when you
send a message with the existing camera checkbox enabled.

You can also start it with `python start_argus.py`. To use another camera,
run `python start_argus.py --camera 1`. Internet access and your configured Groq
API key are still needed for generated conversation.

Startup errors appear in `.dist/argus.log` or `.dist/launcher.log`.
If you use a particular Python installation, set the `ARGUS_PYTHON` environment
variable to its full `python.exe` path.
The launcher checks that the selected interpreter is Python 3.10 or newer and
has the app's dependencies. Older installations such as Python 3.7 are skipped.
The selected Python path and version are recorded in `.dist/argus.log`.

## Remember a person

Keep camera capture enabled and make sure exactly one face is visible. In the
conversation, say for example: **Remember me. Name: Testperson. Info: I am building ARGUS.**
ARGUS can call its `remember_person` tool with those two inputs. The tool returns
`{"status":"saved","name":"Testperson","info":"I am building ARGUS."}` on success,
or `{"status":"error","error":"reason"}` on failure. The result is also shown
under the camera status. No photo is stored.

Name, info, and the face embedding are stored together in a local profile under
`code_vision/identities/person_*.json`. Later camera captures load these profiles
and include the matching person's name and info in ARGUS's scene context, even
after restarting or starting a new conversation. Existing `.npy` face records
continue to work. General conversation notes remain in `memory.jsonl`.

To rebuild the EXE, run `python build_exe.py` on Windows.
Run its integration test with `python -m unittest discover -s tests -v`
after closing ARGUS. The test does not open the camera, play speech, call Groq,
or control hardware.
