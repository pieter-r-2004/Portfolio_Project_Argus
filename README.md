# Project Argus

## What it is

A second-year prototype that combines browser-based AI chat, speech synthesis, and optional webcam context. Its desktop interface simulates robot actions.

## What I did

I worked on connecting the chat interface to the language model, speech output, and conversation memory. The prototype can also remember a person through a local face-recognition profile and use that information in later conversations.

## What it was originally meant to do

It should have been able to walk around and be annoying to anyone it could see or hear, but because of hardware problems I was never able to get the hardware working. If you start ARGUS and give it an API key, you can still see the action tags it generates.

## Running it

See [RUN_ARGUS.md](RUN_ARGUS.md) for setup. In short: install the requirements with `python -m pip install -r requirements.txt`, put your `GROQ_API_KEY` in a `.env` file in the project root, then run `python start_argus.py` (or build the Windows launcher with `python build_exe.py`).
