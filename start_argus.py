"""Start the PC-only ARGUS app. ARGUS.exe calls this Python entry point."""

import argparse
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import socket
import sys
import threading
import traceback
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:8765'


def open_browser():
    if os.environ.get('ARGUS_BROWSER_VIA_LAUNCHER') == '1':
        # The EXE opens the browser outside the camera/speech process job, so
        # quitting ARGUS cannot close the user's browser processes.
        print('ARGUS_OPEN_BROWSER', file=sys.__stdout__, flush=True)
    else:
        webbrowser.open(URL)


class ExclusiveHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def already_running():
    try:
        with urlopen(URL + '/api/state', timeout=1) as response:
            state = json.load(response)
        return (
            isinstance(state, dict)
            and isinstance(state.get('events'), list)
            and Path(state.get('memory_file', '')) == ROOT / 'code_parsing_commands' / 'memory.jsonl'
        )
    except (URLError, TimeoutError, ValueError, TypeError):
        return False


def main():
    if sys.version_info < (3, 10):
        raise RuntimeError('ARGUS needs Python 3.10 or newer. Start it with Python 3.12 or the updated ARGUS.exe.')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--camera', type=int, default=0)
    parser.add_argument('--no-browser', action='store_true', help='Run without browser or control window')
    args = parser.parse_args()
    if already_running():
        if not args.no_browser:
            open_browser()
        return

    # eSpeak's standard Windows installer may not add itself to PATH.
    if shutil.which('espeak-ng') is None:
        for variable in ('ProgramFiles', 'ProgramFiles(x86)'):
            directory = Path(os.environ.get(variable, 'C:/Program Files')) / 'eSpeak NG'
            if (directory / 'espeak-ng.exe').is_file():
                os.environ['PATH'] = str(directory) + os.pathsep + os.environ.get('PATH', '')
                break

    from code_parsing_commands.dialogue_web import Handler

    Handler.monitor.camera = args.camera
    try:
        server = ExclusiveHTTPServer(('127.0.0.1', 8765), Handler)
    except OSError:
        # Another double-click may have started ARGUS after the initial check.
        if already_running():
            if not args.no_browser:
                open_browser()
            return
        raise RuntimeError('Port 8765 is occupied. Close the application using it and retry.')

    try:
        if args.no_browser:
            server.serve_forever()
            return

        import tkinter as tk
        from tkinter import ttk

        window = tk.Tk()
        window.title('ARGUS')
        window.resizable(False, False)
        frame = ttk.Frame(window, padding=22)
        frame.pack()
        ttk.Label(frame, text='ARGUS is running', font=('Segoe UI', 16, 'bold')).pack(anchor='w')
        ttk.Label(frame, text='Use the conversation interface in your browser.\nActions are simulated on this PC.', padding=(0, 10)).pack(anchor='w')
        ttk.Button(frame, text='Open conversation', command=open_browser).pack(fill='x', pady=5)
        ttk.Button(frame, text='Quit ARGUS', command=window.destroy).pack(fill='x', pady=5)
        window.protocol('WM_DELETE_WINDOW', window.destroy)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        open_browser()
        try:
            window.mainloop()
        finally:
            Handler.monitor.stop()
            server.shutdown()
            worker.join(timeout=3)
    finally:
        server.server_close()


if __name__ == '__main__':
    log_directory = ROOT / '.dist'
    log_directory.mkdir(exist_ok=True)
    with (log_directory / 'argus.log').open('a', encoding='utf-8', buffering=1) as log:
        sys.stdout = log
        sys.stderr = log
        try:
            print('ARGUS Python: ' + sys.executable + ' | ' + sys.version.replace('\n', ' '))
            main()
        except Exception:
            traceback.print_exc()
            sys.exit(1)
