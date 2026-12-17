"""Bounded, memory-only view of Assist activity; never retain system prompts."""
from collections import OrderedDict
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone


def clean(value):
    if is_dataclass(value):
        return clean(asdict(value))
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()
                if k not in ('native', 'thinking_content', 'attachments')}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value[:60]]
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, str):
        return value[:12000]
    return value


class Activity:
    def __init__(self):
        self.records = OrderedDict()
        self.runs = OrderedDict()

    def record(self, key):
        if key not in self.records:
            self.records[key] = dict(id=key, created=self.now(), updated=self.now(),
                                     messages=[], pending='', events=[], chunks=0)
        self.records.move_to_end(key)
        while len(self.records) > 20:
            self.records.popitem(last=False)
        item = self.records[key]
        item['updated'] = self.now()
        return item

    @staticmethod
    def now():
        return datetime.now(timezone.utc).isoformat()

    def chat(self, key, event, data):
        if event == 'deleted':
            return None  # Keep recent history after HA expires its chat session.
        item = self.record(key)
        if event in ('created', 'updated'):
            item['messages'] = [clean(m) for m in data['chat_log']['content']
                                if m['role'] != 'system'][-60:]
        elif event == 'content_added':
            message = clean(data['content'])
            if message['role'] != 'system':
                item['messages'] = (item['messages'] + [message])[-60:]
            if message['role'] == 'assistant':
                item['pending'] = ''
                item['pending_tools'] = []
        elif event == 'delta':
            delta = data['delta']
            if delta.get('role') == 'assistant':
                item['pending'] = ''
                item['pending_tools'] = []
            if delta.get('content'):
                item['pending'] = (item['pending'] + delta['content'])[-24000:]
                item['chunks'] += 1
            if delta.get('tool_calls'):
                item['pending_tools'] = clean(delta['tool_calls'])
        return item

    def pipeline(self, run, satellite, event, data):
        if event == 'run-start':
            self.runs[run] = data.get('conversation_id') or run
            while len(self.runs) > 40:
                self.runs.popitem(last=False)
        key = self.runs.get(run, run)
        item = self.record(key)
        item['satellite'] = satellite
        item['stage'] = event
        if not item['events'] or item['events'][-1]['type'] != event:
            item['events'] = (item['events'] + [dict(type=event, time=self.now())])[-40:]
        if event == 'intent-start':
            item['input'] = data.get('intent_input', '')[:12000]
            item['agent'] = data.get('engine')
        elif event == 'stt-end':
            item['input'] = data.get('stt_output', {}).get('text', '')[:12000]
        elif event == 'intent-end':
            output = data.get('intent_output', {})
            item['reply'] = output.get('response', {}).get('speech', {}).get('plain', {}).get('speech', '')[:12000]
        elif event == 'error':
            item['error'] = clean(data)
        return item
