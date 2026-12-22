"""No Home Assistant runtime required for telemetry reducer tests."""
import unittest
from dataclasses import dataclass

from model import Activity, clean


class ActivityTests(unittest.TestCase):
    def test_stream_final_and_tool_result(self):
        activity = Activity()
        activity.chat('a', 'created', {'chat_log': {'content': [
            {'role': 'system', 'content': 'secret system prompt'},
            {'role': 'user', 'content': 'What time is it?'}]}})
        for text in ['It is ', 'noon.']:
            item = activity.chat('a', 'delta', {'delta': {'content': text}})
        self.assertEqual(item['pending'], 'It is noon.')
        self.assertEqual(item['chunks'], 2)
        activity.chat('a', 'content_added', {'content': {'role': 'assistant', 'content': 'It is noon.'}})
        self.assertEqual(item['pending'], '')
        self.assertEqual(len(item['messages']), 2)
        self.assertNotIn('secret', str(item))
        activity.chat('a', 'content_added', {'content': {
            'role': 'tool_result', 'tool_call_id': '1', 'tool_name': 'GetTime',
            'result': {'data': {'time': '12:00'}, 'error': False}}})
        self.assertEqual(item['messages'][-1]['tool_name'], 'GetTime')
        activity.chat('a', 'deleted', {})
        self.assertIn('a', activity.records)

    def test_pipeline_links_conversation_and_native_reply(self):
        activity = Activity()
        activity.pipeline('run', 'assist_satellite.pc', 'run-start', {'conversation_id': 'a', 'tts_output': {'token': 'secret'}})
        item = activity.pipeline('run', 'assist_satellite.pc', 'intent-start', {'intent_input': 'hello', 'engine': 'native'})
        self.assertEqual(item['id'], 'a')
        activity.pipeline('run', None, 'intent-end', {'intent_output': {'response': {'speech': {'plain': {'speech': 'Hi'}}}}})
        self.assertEqual(item['reply'], 'Hi')
        self.assertNotIn('secret', str(item))
        for _ in range(100):
            activity.pipeline('run', None, 'intent-progress', {})
        self.assertLess(len(item['events']), 10)

    def test_bounds_and_concurrency(self):
        activity = Activity()
        for i in range(100):
            activity.pipeline(str(i), None, 'run-start', {})
        self.assertEqual(len(activity.records), 20)
        self.assertEqual(len(activity.runs), 40)
        for key, text in [('a', 'one'), ('b', 'two'), ('a', ' three')]:
            activity.chat(key, 'delta', {'delta': {'content': text}})
        self.assertEqual(activity.records['a']['pending'], 'one three')
        self.assertEqual(activity.records['b']['pending'], 'two')

    def test_clean_dataclasses_and_private_fields(self):
        @dataclass
        class Tool:
            id: str
            tool_name: str
            tool_args: dict
        result = clean({'tool_calls': [Tool('x', 'Time', {})], 'thinking_content': 'private', 'native': object()})
        self.assertEqual(result, {'tool_calls': [{'id': 'x', 'tool_name': 'Time', 'tool_args': {}}]})
        self.assertEqual(len(clean('x' * 50000)), 12000)


if __name__ == '__main__':
    unittest.main()
