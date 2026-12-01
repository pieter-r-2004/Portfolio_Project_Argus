# ARGUS vision

This local OpenCV pipeline defaults to five inferences per second and can be configured
up to ten FPS. It detects common objects and people with NanoDet, detects faces with
YuNet, and recognizes locally registered people with SFace.

## Setup on Windows

Install Python 3.12 from <https://www.python.org/downloads/windows/>. During setup,
enable **Add Python to PATH**. Then open a new PowerShell window in PROJECT_ARGUS:

```powershell
python -m pip install -r requirements.txt
```

## Run

Open the camera preview and print five JSON observations per second:

```powershell
python code_vision\vision.py
```

Choose another rate between 0.05 and 10 FPS:

```powershell
python code_vision\vision.py --fps 8
```

Press `Q` or Escape to stop.

Every processed frame also updates `latest_scene.json` atomically. ARGUS's brain reads
this file before each LLM request, ignores it when it is more than ten seconds old, and
sends the LLM a compact scene summary containing people, identities, objects, approximate
positions and distances, nearby relationships, and changes since the preceding frame.

Process one frame and exit:

```powershell
python code_vision\vision.py --once --no-preview
```

If the wrong camera opens, try `--camera 1` or `--camera 2`.

## Register a person

Make sure exactly one well-lit face is visible, then run:

```powershell
python code_vision\vision.py --register Testperson
```

This saves a local SFace embedding in `code_vision\identities\Testperson.npy`.
Register only people who have consented. Delete that file to forget the identity.

## Run vision and conversation together

Run the project launcher:

```powershell
.\start_dialogue_gui.ps1
```

The conversation GUI has a **Capture a fresh camera frame when I send a message** setting,
enabled by default. When enabled, sending a message opens the camera, captures and analyzes
one frame, closes the camera, and then calls the LLM. Vision therefore does not run continuously.

For a different camera or vision rate:

```powershell
.\start_dialogue_gui.ps1 -Camera 1
```
