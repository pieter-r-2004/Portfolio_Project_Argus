"""Local person profiles and the camera-backed remember_person function tool."""

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata

import numpy as np

IDENTITIES = Path(__file__).resolve().parent / 'identities'
VISION_SCRIPT = Path(__file__).with_name('vision.py')
PERSON_TOOL = {
    'type': 'function',
    'function': {
        'name': 'remember_person',
        'description': (
            'Remember the one person currently visible to the camera by saving their '
            'face, supplied name and information locally. Use when the user asks to '
            'remember or register that person. Exactly one face must be visible. '
            'Returns status saved, or status error with an error reason.'
        ),
        'parameters': {
            'type': 'object',
            'properties': {
                'name': {'type': 'string', 'description': "The person's stated name", 'minLength': 1, 'maxLength': 80},
                'info': {'type': 'string', 'description': 'Information the user wants associated with this person; empty if none supplied', 'maxLength': 1000},
            },
            'required': ['name', 'info'],
            'additionalProperties': False,
        },
    },
}


def validate_person_input(name, info):  ### misvalue errors
    if not isinstance(name, str) or not isinstance(info, str):
        raise ValueError('name and info must both be strings')
    name = unicodedata.normalize('NFKC', name).strip()
    info = info.strip()
    if not 1 <= len(name) <= 80 or not any(character.isalnum() for character in name):
        raise ValueError('name must contain 1 to 80 characters and include a letter or number')
    if any(not (character.isalnum() or character in " -_'.") for character in name):
        raise ValueError('name contains unsupported characters')
    if name.casefold() in {'unknown', 'none', 'unidentified'}:
        raise ValueError('Use the person\'s actual name instead of unknown or none')
    if len(info) > 1000:
        raise ValueError('info must be at most 1000 characters')
    return name, info


def _embedding(feature): ### embedings
    vector = np.asarray(feature, dtype=np.float32).reshape(-1)
    if vector.size != 128 or not np.isfinite(vector).all() or np.linalg.norm(vector) <= 0:
        raise ValueError('Face embedding must contain 128 finite, nonzero values')
    return vector


### save and load person profiles
def save_person_profile(name, info, feature, *, directory=IDENTITIES, supersedes=()):
    name, info = validate_person_input(name, info)
    vector = _embedding(feature)
    supersedes = sorted({validate_person_input(alias, '')[0] for alias in supersedes})
    destination = Path(directory)
    destination.mkdir(parents=True, exist_ok=True)
    identifier = hashlib.sha256(name.casefold().encode('utf-8')).hexdigest()[:24]
    path = destination / ('person_' + identifier + '.json')
    record = {
        'schema_version': 1, 'name': name, 'info': info,
        'embedding': vector.tolist(),
        'supersedes': supersedes,
        'updated_at': datetime.now().astimezone().isoformat(timespec='microseconds'),
    }
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=destination, suffix='.tmp', delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(record, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return path

### 
def load_person_profiles(directory=IDENTITIES):
    profiles = []
    for path in sorted(Path(directory).glob('person_*.json')):
        try:
            record = json.loads(path.read_text(encoding='utf-8'))
            name, info = validate_person_input(record['name'], record['info'])
            vector = _embedding(record['embedding'])
            aliases = record.get('supersedes', [])
            if not isinstance(aliases, list):
                raise ValueError('Invalid superseded identities')
            aliases = [validate_person_input(alias, '')[0] for alias in aliases]
            updated_at = datetime.fromisoformat(record['updated_at'])
            profiles.append({
                'name': name, 'info': info, 'embedding': vector.tolist(),
                'supersedes': aliases, 'updated_at': updated_at.timestamp(),
            })
        except (OSError, ValueError, TypeError, KeyError):
            continue
    # Apply older updates first; the latest supplied name takes precedence,
    # including a correction back to an earlier name.
    return sorted(profiles, key=lambda profile: profile['updated_at'])


### captures the person using the camera to capture a face and save it with the name and info
def remember_person(name, info, *, camera=0):
    """Capture and enroll locally; every failure is a structured tool result."""
    try:
        name, info = validate_person_input(name, info)
        options = {'creationflags': subprocess.CREATE_NO_WINDOW} if sys.platform == 'win32' else {}
        result = subprocess.run(
            [sys.executable, str(VISION_SCRIPT), '--remember-person', '--camera', str(camera), '--no-preview'],
            input=json.dumps({'name': name, 'info': info}), capture_output=True,
            text=True, encoding='utf-8', timeout=20, **options,
        )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            raise RuntimeError(detail[-1] if detail else 'Camera enrollment failed')
        response = json.loads(result.stdout)
        if not isinstance(response, dict) or response.get('status') != 'saved':
            raise ValueError('Camera enrollment did not confirm that the profile was saved')
        return {'status': 'saved', 'name': name, 'info': info}
    except subprocess.TimeoutExpired:
        return {'status': 'error', 'error': 'Camera enrollment timed out; try again with one face visible'}
    except (OSError, ValueError, TypeError, RuntimeError) as error:
        return {'status': 'error', 'error': str(error)}
