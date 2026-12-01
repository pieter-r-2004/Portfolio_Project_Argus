import json
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
from copy import deepcopy

from code_ai.brain import generate_dialogue

REPLY = '<normal>Saved your name.</normal><memory>none</memory>'


def stream(content=None, arguments=None, *, function='remember_person'):
    if arguments is None:
        return [NS(choices=[NS(delta=NS(content=content, tool_calls=None))])]
    return [NS(choices=[NS(delta=NS(content=None, tool_calls=[NS(
        index=0, id='call_person' if index == 0 else None,
        function=NS(name=function if index == 0 else None, arguments=fragment)
    )]))]) for index, fragment in enumerate([arguments[:12], arguments[12:]])]


class FakeClient:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.requests.append(deepcopy(kwargs))
        return next(self.replies)


class BrainPersonToolTests(unittest.TestCase):
    def test_streamed_tool_saves_before_model_gets_result(self):
        client = FakeClient([stream(arguments=json.dumps({'name': 'Testperson', 'info': 'Building ARGUS'})), stream(REPLY)])
        saved = []

        def enroll(name, info):
            saved.append((name, info))
            return {'status': 'saved', 'name': name, 'info': info}

        with patch('code_ai.brain.read_vision_context', return_value=None):
            result = generate_dialogue('Remember me, Testperson, building ARGUS', client=client, remember_person_handler=enroll)
        self.assertEqual(result, REPLY)
        self.assertEqual(saved, [('Testperson', 'Building ARGUS')])
        tool_message = next(message for message in client.requests[1]['messages'] if message['role'] == 'tool')
        self.assertEqual(json.loads(tool_message['content'])['status'], 'saved')
        self.assertEqual(tool_message['tool_call_id'], 'call_person')
        self.assertEqual(client.requests[1]['tool_choice'], 'none')

    def test_invalid_arguments_return_error_without_enrollment(self):
        client = FakeClient([stream(arguments='{"name":"Testperson"}'), stream('<normal>I need the information too.</normal><memory>none</memory>')])
        def enroll(*args):
            self.fail('Invalid arguments must not enroll a face')
        with patch('code_ai.brain.read_vision_context', return_value=None):
            generate_dialogue('Remember me', client=client, remember_person_handler=enroll)
        tool_message = next(message for message in client.requests[1]['messages'] if message['role'] == 'tool')
        self.assertEqual(json.loads(tool_message['content'])['status'], 'error')
        self.assertIn('info', json.loads(tool_message['content'])['error'])

    def test_existing_no_tool_dialogue_and_repair_still_work(self):
        client = FakeClient([stream('untagged'), stream(REPLY)])
        with patch('code_ai.brain.read_vision_context', return_value=None):
            self.assertEqual(generate_dialogue('Hello', client=client), REPLY)
        self.assertEqual(len(client.requests), 2)

    def test_enrollment_error_reaches_model_and_format_repair_still_works(self):
        client = FakeClient([
            stream(arguments=json.dumps({'name': 'Testperson', 'info': ''})),
            stream('untagged'),
            stream('<normal>Please make sure only one face is visible.</normal><memory>none</memory>'),
        ])
        def enroll(name, info):
            return {'status': 'error', 'error': 'Registration needs exactly one visible face; detected 2'}
        with patch('code_ai.brain.read_vision_context', return_value=None):
            dialogue = generate_dialogue('Remember Testperson', client=client, remember_person_handler=enroll)
        self.assertIn('one face', dialogue)
        tool_message = next(message for message in client.requests[1]['messages'] if message['role'] == 'tool')
        self.assertEqual(json.loads(tool_message['content'])['error'], 'Registration needs exactly one visible face; detected 2')
        self.assertEqual(len(client.requests), 3)

    def test_repeated_tool_request_cannot_repeat_enrollment(self):
        call = json.dumps({'name': 'Testperson', 'info': ''})
        client = FakeClient([stream(arguments=call), stream(arguments=call)])
        saved = []
        def enroll(name, info):
            saved.append(name)
            return {'status': 'saved', 'name': name, 'info': info}
        with patch('code_ai.brain.read_vision_context', return_value=None), self.assertRaisesRegex(ValueError, 'more than one'):
            generate_dialogue('Remember Testperson', client=client, remember_person_handler=enroll)
        self.assertEqual(saved, ['Testperson'])


if __name__ == '__main__':
    unittest.main()
