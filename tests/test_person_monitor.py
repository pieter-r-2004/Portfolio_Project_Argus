import unittest
from unittest.mock import patch

from code_parsing_commands.dialogue_web import Monitor


class PersonMonitorTests(unittest.TestCase):
    def test_camera_disabled_returns_error_without_enrolling(self):
        monitor = Monitor()
        with patch('code_parsing_commands.dialogue_web.remember_person', side_effect=AssertionError('Camera must stay off')):
            result = monitor._remember_person('Testperson', '', camera_enabled=False)
        self.assertEqual(result['status'], 'error')
        self.assertIn('camera', result['error'].lower())
        self.assertEqual(monitor.snapshot()['person_result'], result)

    def test_selected_camera_and_success_are_reported(self):
        monitor = Monitor()
        monitor.camera = 2
        def enroll(name, info, *, camera):
            if camera != 2:
                raise ValueError('Wrong camera selected')
            return {'status': 'saved', 'name': name, 'info': info}
        with patch('code_parsing_commands.dialogue_web.remember_person', side_effect=enroll):
            result = monitor._remember_person('Testperson', 'Building ARGUS')
        self.assertEqual(result, {'status': 'saved', 'name': 'Testperson', 'info': 'Building ARGUS'})
        self.assertEqual(monitor.snapshot()['person_result'], result)

    def test_cancelled_registration_never_opens_camera(self):
        monitor = Monitor()
        monitor.stop_requested.set()
        with patch('code_parsing_commands.dialogue_web.remember_person', side_effect=AssertionError('Camera must stay off')):
            result = monitor._remember_person('Testperson', '')
        self.assertEqual(result['status'], 'error')
        self.assertIn('stop', result['error'].lower())


if __name__ == '__main__':
    unittest.main()
