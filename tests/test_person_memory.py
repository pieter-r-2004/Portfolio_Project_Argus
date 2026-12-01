import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np


class PersonMemoryTests(unittest.TestCase):
    def test_saved_profile_survives_reload_and_failed_update(self):
        from code_vision.person_memory import save_person_profile, load_person_profiles
        feature = np.arange(1, 129, dtype=np.float32).reshape(1, -1)
        with tempfile.TemporaryDirectory() as directory:
            path = save_person_profile('Testperson', 'Building ARGUS', feature, directory=directory)
            self.assertEqual(path.parent, Path(directory))
            profile = load_person_profiles(directory)[0]
            self.assertEqual((profile['name'], profile['info']), ('Testperson', 'Building ARGUS'))
            np.testing.assert_allclose(profile['embedding'], feature.reshape(-1))
            before = path.read_bytes()
            with patch('code_vision.person_memory.os.replace', side_effect=OSError('disk unavailable')):
                with self.assertRaises(OSError):
                    save_person_profile('Testperson', 'replacement', feature, directory=directory)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(len(list(Path(directory).iterdir())), 1)
            save_person_profile('testperson', 'Updated information', feature, directory=directory)
            self.assertEqual(len(load_person_profiles(directory)), 1)
            self.assertEqual(load_person_profiles(directory)[0]['info'], 'Updated information')

    def test_invalid_inputs_do_not_write_profiles(self):
        from code_vision.person_memory import save_person_profile
        feature = np.ones((1, 128), dtype=np.float32)
        with tempfile.TemporaryDirectory() as directory:
            for name, info in [('', 'info'), ('../Testperson', 'info'), ('unknown', ''), ('Testperson', None)]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    save_person_profile(name, info, feature, directory=directory)
            with self.assertRaises(ValueError):
                save_person_profile('Testperson', '', np.zeros((1, 128)), directory=directory)
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_tool_reports_saved_and_capture_errors(self):
        from code_vision.person_memory import remember_person
        import subprocess
        success = {'status': 'saved', 'name': 'Testperson', 'info': 'Building ARGUS'}
        with patch('code_vision.person_memory.subprocess.run', return_value=subprocess.CompletedProcess([], 0, json.dumps(success), '')):
            self.assertEqual(remember_person('Testperson', 'Building ARGUS'), success)
        with patch('code_vision.person_memory.subprocess.run', side_effect=subprocess.TimeoutExpired('vision', 20)):
            result = remember_person('Testperson', '')
        self.assertEqual(result['status'], 'error')
        self.assertIn('timed out', result['error'].lower())
        with patch('code_vision.person_memory.subprocess.run', return_value=subprocess.CompletedProcess([], 1, '', 'Registration needs exactly one visible face; detected 2')):
            result = remember_person('Testperson', '')
        self.assertEqual(result['status'], 'error')
        self.assertIn('detected 2', result['error'])

    def test_next_vision_instance_recognizes_profile_and_preserves_legacy(self):
        from code_vision import vision
        from code_vision.person_memory import save_person_profile
        feature = np.arange(1, 129, dtype=np.float32).reshape(1, -1)
        legacy = np.arange(128, 0, -1, dtype=np.float32).reshape(1, -1)
        with tempfile.TemporaryDirectory() as directory:
            identities = Path(directory)
            np.save(identities / 'Legacyexample.npy', legacy)
            save_person_profile('Testperson', 'Building ARGUS', feature, directory=directory)
            with patch.object(vision, 'IDENTITIES', identities), patch.object(vision, 'SCENE_FILE', identities / 'scene.json'):
                detector = vision.ArgusVision(0.45)
                self.assertEqual(detector.identify(feature)[0], 'Testperson')
                self.assertEqual(detector.identify(legacy)[0], 'Legacyexample')
                face = np.array([[10, 10, 20, 20] + [0] * 11], dtype=np.float32)
                with patch.object(detector, 'detect_faces', return_value=face), patch.object(detector, 'face_feature', return_value=feature), patch.object(detector.objects, 'detect', return_value=np.empty((0, 6))):
                    scene, _ = detector.process(np.zeros((100, 100, 3), dtype=np.uint8))
                self.assertEqual(scene['people'][0]['name'], 'Testperson')
                self.assertEqual(scene['people'][0]['info'], 'Building ARGUS')
                from code_ai.brain import read_vision_context
                context = read_vision_context(identities / 'scene.json')
                self.assertEqual(context['people'][0]['name'], 'Testperson')
                self.assertEqual(context['people'][0]['info'], 'Building ARGUS')

    def test_enrollment_requires_exactly_one_face(self):
        from code_vision import vision
        with tempfile.TemporaryDirectory() as directory, patch.object(vision, 'IDENTITIES', Path(directory)):
            detector = vision.ArgusVision(0.45)
            frame = np.zeros((100, 100, 3), dtype=np.uint8)
            for count in (0, 2):
                with self.subTest(count=count), patch.object(detector, 'detect_faces', return_value=np.zeros((count, 15))), self.assertRaisesRegex(ValueError, 'exactly one'):
                    detector.remember_person(frame, 'Testperson', 'Building ARGUS')
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_newly_supplied_name_supersedes_previous_face_label_after_reload(self):
        from code_vision import vision
        feature = np.arange(1, 129, dtype=np.float32).reshape(1, -1)
        face = np.array([[10, 10, 20, 20] + [0] * 11], dtype=np.float32)
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        with tempfile.TemporaryDirectory() as directory, patch.object(vision, 'IDENTITIES', Path(directory)):
            np.save(Path(directory) / 'OldName.npy', feature)
            detector = vision.ArgusVision(0.45)
            with patch.object(detector, 'detect_faces', return_value=face), patch.object(detector, 'face_feature', return_value=feature):
                detector.remember_person(frame, 'CorrectName', 'Person information')
            reloaded = vision.ArgusVision(0.45)
            self.assertEqual(reloaded.identify(feature)[0], 'CorrectName')
            self.assertEqual(reloaded.identity_info['CorrectName'], 'Person information')
            self.assertTrue((Path(directory) / 'OldName.npy').is_file(), 'Keep the old record recoverable')
            with patch.object(reloaded, 'detect_faces', return_value=face), patch.object(reloaded, 'face_feature', return_value=feature):
                reloaded.remember_person(frame, 'OldName', 'Updated again')
            corrected_back = vision.ArgusVision(0.45)
            self.assertEqual(corrected_back.identify(feature)[0], 'OldName')
            self.assertEqual(corrected_back.identity_info['OldName'], 'Updated again')


if __name__ == '__main__':
    unittest.main()
