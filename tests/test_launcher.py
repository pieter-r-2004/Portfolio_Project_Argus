"""Exercise the real EXE without opening a browser or camera."""
import json
import os
import socket
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
URL = 'http://127.0.0.1:8765'


def request(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = Request(URL + path, data=data, headers={'Content-Type': 'application/json'})
    with urlopen(req, timeout=1) as response:
        return response.read().decode()


class LauncherTests(unittest.TestCase):
    def test_executable_cleans_up_python_child_processes(self):
        # A real descendant must stop when the Python entry point exits, as
        # camera capture and eSpeak should when the control window closes.
        import ctypes
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            shutil_exe = folder / 'ARGUS.exe'
            shutil_exe.write_bytes((ROOT / 'ARGUS.exe').read_bytes())
            (folder / 'start_argus.py').write_text(
                'import pathlib, subprocess, sys, time\n'
                'child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])\n'
                'pathlib.Path(__file__).with_name("child.pid").write_text(str(child.pid))\n'
                'time.sleep(0.5)\n', encoding='utf-8')
            child_pid = None
            try:
                result = subprocess.run([str(shutil_exe), '--no-browser'], timeout=10)
                self.assertEqual(result.returncode, 0)
                child_pid = int((folder / 'child.pid').read_text())
                kernel = ctypes.WinDLL('kernel32', use_last_error=True)
                kernel.OpenProcess.restype = ctypes.c_void_p
                kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
                kernel.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
                kernel.CloseHandle.argtypes = [ctypes.c_void_p]
                handle = kernel.OpenProcess(0x100000, False, child_pid)
                if handle:
                    try:
                        self.assertEqual(kernel.WaitForSingleObject(handle, 2000), 0,
                                         'Python exited but its camera/speech child remained running')
                    finally:
                        kernel.CloseHandle(handle)
            finally:
                if child_pid:
                    subprocess.run(['taskkill.exe', '/PID', str(child_pid), '/T', '/F'],
                                   capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)

    def test_executable_starts_pc_app_and_reuses_running_server(self):
        exe = ROOT / 'ARGUS.exe'
        self.assertTrue(exe.is_file(), 'Build ARGUS.exe first with python build_exe.py')
        try:
            request('/api/state')
        except (URLError, TimeoutError):
            pass
        else:
            self.fail('Close the running ARGUS instance before this integration test')
        process = subprocess.Popen([str(exe), '--no-browser'], cwd=tempfile.gettempdir())
        try:
            deadline = time.monotonic() + 20
            while True:
                try:
                    state = json.loads(request('/api/state'))
                    break
                except (URLError, TimeoutError):
                    if time.monotonic() >= deadline:
                        self.fail('EXE did not start the Python conversation server')
                    time.sleep(0.2)
            self.assertEqual(state['status'], 'ready')
            self.assertEqual(Path(state['memory_file']), ROOT / 'code_parsing_commands' / 'memory.jsonl')
            self.assertIn('DEMO ACTIONS', request('/'))
            sample = json.loads(request('/api/sample'))
            preview = json.loads(request('/api/preview', {'text': sample['text']}))
            self.assertEqual(len(preview['events']), 12)
            self.assertEqual(preview['events'][0]['type'], 'action')
            self.assertEqual(preview['events'][0]['name'], 'look left')
            duplicate = subprocess.run([str(exe), '--no-browser'], timeout=10)
            self.assertEqual(duplicate.returncode, 0)
            self.assertEqual(json.loads(request('/api/state'))['events'], preview['events'])
            self.assertIsNone(process.poll())
        finally:
            if process.poll() is None:
                subprocess.run(
                    [os.path.join(os.environ['WINDIR'], 'System32', 'taskkill.exe'),
                     '/PID', str(process.pid), '/T', '/F'],
                    capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                )
                process.wait(timeout=10)

    def test_python_control_window_quits_its_server(self):
        import sys
        import tkinter as tk
        sys.path.insert(0, str(ROOT))
        import start_argus

        real_tk = tk.Tk
        errors = []
        checked = []

        def control_window():
            window = real_tk()
            window.withdraw()

            def check_and_quit():
                try:
                    self.assertEqual(window.title(), 'ARGUS')
                    self.assertEqual(json.loads(request('/api/state'))['status'], 'ready')
                    with socket.socket() as competing:
                        competing.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        with self.assertRaises(OSError, msg='A second process can bind the ARGUS port'):
                            competing.bind(('127.0.0.1', 8765))
                    frame = window.winfo_children()[0]
                    quit_button = next(child for child in frame.winfo_children()
                                       if child.cget('text') == 'Quit ARGUS')
                    checked.append(True)
                    quit_button.invoke()
                except BaseException as error:
                    errors.append(error)
                    window.destroy()

            window.after(500, check_and_quit)
            return window

        # Prevent opening the user's browser while exercising the real Tk window,
        # HTTP server, and Quit button together.
        with patch.object(sys, 'argv', ['start_argus.py']), patch.object(tk, 'Tk', control_window), patch.object(start_argus.webbrowser, 'open', return_value=True):
            start_argus.main()
        if errors:
            raise errors[0]
        self.assertEqual(checked, [True])
        with self.assertRaises((URLError, TimeoutError)):
            request('/api/state')


if __name__ == '__main__':
    unittest.main()
