"""Check the interpreter the actual EXE selects, not the test runner's Python."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RuntimeSelectionTests(unittest.TestCase):
    def test_exe_selects_supported_python_with_app_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            exe = folder / 'ARGUS.exe'
            source = Path(os.environ.get('ARGUS_TEST_EXE', str(ROOT / 'ARGUS.exe')))
            exe.write_bytes(source.read_bytes())
            (folder / 'start_argus.py').write_text(
                'import json, pathlib, sys\n'
                'pathlib.Path(__file__).with_name("runtime.json").write_text('
                'json.dumps({"version": list(sys.version_info[:3]), "exe": sys.executable}))\n',
                encoding='utf-8')
            environment = os.environ.copy()
            environment.pop('ARGUS_PYTHON', None)
            result = subprocess.run([str(exe), '--no-browser'], env=environment, timeout=20)
            self.assertEqual(result.returncode, 0)
            runtime = json.loads((folder / 'runtime.json').read_text())
            self.assertGreaterEqual(tuple(runtime['version']), (3, 10), runtime['exe'])
            dependencies = subprocess.run(
                [runtime['exe'], '-B', '-c', 'import groq, numpy, cv2, tkinter'],
                capture_output=True, text=True, timeout=15)
            self.assertEqual(dependencies.returncode, 0, dependencies.stderr)


if __name__ == '__main__':
    unittest.main()
