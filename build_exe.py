"""Build ARGUS.exe using Windows' installed .NET compiler; no downloads needed."""
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
framework = Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Microsoft.NET'
compiler = framework / 'Framework64/v4.0.30319/csc.exe'
if not compiler.is_file():
    compiler = framework / 'Framework/v4.0.30319/csc.exe'
if not compiler.is_file():
    raise SystemExit('The Windows .NET Framework C# compiler was not found.')

subprocess.run([
    str(compiler), '/nologo', '/target:winexe', '/optimize+',
    '/reference:System.Windows.Forms.dll', '/out:' + str(ROOT / 'ARGUS.exe'),
    str(ROOT / 'tools/ArgusLauncher.cs'),
], check=True)
print('Built:', ROOT / 'ARGUS.exe')
