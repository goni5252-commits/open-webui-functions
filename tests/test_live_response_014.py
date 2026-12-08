"""OWUI 0.14 UI lifecycle regression, no provider requests.

Chat.svelte applySequencedCompletionEvent ignores response:completion and
repeated done snapshots after message.done. The output renderer prefers output
items over legacy content. Model those two rules, including a stale empty item.
"""
import copy
import unittest
from unittest.mock import AsyncMock
from test_responses import m, completed


class View:
    def __init__(self):
        self.done = False
        self.output = [{'type': 'message', 'content': [{'type': 'output_text', 'text': ''}]}]
        self.content = ''

    async def emit(self, event):
        data = event.get('data', {})
        kind = event['type']
        if kind == 'chat:message':
            self.content = data['content']
        elif kind == 'chat:completion':
            if data.get('done') and self.done:
                return
            if 'output' in data:
                self.output = copy.deepcopy(data['output'])
            if data.get('content'):
                self.content = data['content']
            self.done = bool(data.get('done'))

    def text(self):
        return ''.join(p.get('text', '') for item in self.output if item.get('type') == 'message'
                       for p in item.get('content', [])) if self.output else self.content


class LiveResponseTests(unittest.IsolatedAsyncioTestCase):
    async def test_body_visible_before_return_and_final_snapshot_is_not_skipped(self):
        for stream in (False, True):
            for registry in ({}, {'echo': {'spec': {'name': 'echo', 'parameters': {
                    'type': 'object', 'properties': {}}}, 'callable': AsyncMock()}}):
                with self.subTest(stream=stream, tools=bool(registry)):
                    pipe = m.Pipe()
                    view = View()
                    async def impl(body, user, request, emit, *args):
                        await emit({'type': 'chat:message', 'data': {'content': '불쾌한 골짜기 설명'}})
                        self.assertEqual(view.text(), '불쾌한 골짜기 설명')
                        await pipe._emit_completion(emit, content='', usage={'total_tokens': 10}, done=False)
                        self.assertEqual(view.text(), '불쾌한 골짜기 설명')
                        await pipe._emit_completion(emit, content='', done=True)
                        self.assertFalse(view.done)
                        self.assertEqual(view.text(), '불쾌한 골짜기 설명')
                        return '불쾌한 골짜기 설명'
                    pipe._pipe_impl = impl
                    result = await pipe.pipe({'stream': stream}, {}, None, view.emit, None, {}, registry)
                    self.assertEqual(result, '불쾌한 골짜기 설명')
                    # Middleware owns this final saved snapshot after consuming the return.
                    await view.emit({'type': 'chat:completion', 'data': {'done': True,
                        'output': completed('최종 저장 본문')['output']}})
                    self.assertTrue(view.done)
                    self.assertEqual(view.text(), '최종 저장 본문')

    async def test_failure_remains_visible_and_does_not_complete_ui_early(self):
        pipe = m.Pipe()
        pipe._pipe_impl = AsyncMock(side_effect=RuntimeError('offline failure'))
        view = View()
        result = await pipe.pipe({'stream': True}, {}, None, view.emit, None, {}, {})
        self.assertIn('offline failure', result)
        self.assertEqual(view.text(), result)
        self.assertFalse(view.done)

    async def test_actual_streaming_loop_emits_renderable_text_and_defers_done(self):
        pipe = m.Pipe()
        pipe.valves.PERSIST_TOOL_RESULTS = False
        async def api(*args, **kwargs):
            yield {'type': 'response.output_text.delta', 'delta': '실시간 본문'}
            yield {'type': 'response.completed', 'response': completed('실시간 본문')}
        pipe.send_openai_responses_streaming_request = api
        events = []
        async def emit(event):
            events.append(copy.deepcopy(event))
        result = await pipe.pipe({'model': 'openai_responses.gpt-6.2-sol', 'stream': True,
            'messages': [{'role': 'user', 'content': '불쾌한 골짜기란?'}]},
            {'id': 'test'}, None, emit, None, {}, {})
        self.assertIn('실시간 본문', result)
        completions = [e['data'] for e in events if e['type'] == 'chat:completion']
        self.assertTrue(completions)
        self.assertTrue(all(not e.get('done') for e in completions))
        self.assertIn('실시간 본문', str(completions[-1]['output']))
