"""Offline byte-task routing, exact counting and bounded generation regressions."""
import copy
import json
import unittest
from unittest.mock import AsyncMock
from test_responses import m, completed, decision


class ByteTaskTests(unittest.IsolatedAsyncioTestCase):
    async def test_conservative_detection(self):
        for prompt in ("위 세특을 1200바이트로 줄여줘", "본문 바이트 수 계산해줘", "내용 유지하고 1200바이트로 맞춰줘"):
            self.assertTrue(m._byte_task_kind(prompt), prompt)
        for prompt in ("세특을 새로 작성하고 1200바이트로 맞춰줘", "자료를 분석하고 1200바이트로 줄여줘",
                       "바이트 수 계산 함수를 수정해줘", "바이트 계산 방법 설명해줘", "파일을 1200바이트로 줄여줘",
                       "PPT 제작", "문서를 요약하고 1200바이트로 맞춰줘", "세특을 써주고 1200바이트로 맞춰줘", "나이스 기준 바이트 수 확인해줘", "다음을 요약해줘\n```text\n바이트 수 계산해줘\n```", "바이트 비용이 얼마야?"):
            self.assertFalse(m._byte_task_kind(prompt), prompt)

    async def test_local_count_unicode_whitespace_and_source_not_instructions(self):
        text = "가 A\n🙂\t"
        answer = m._local_byte_answer("아래 바이트 수 계산해줘\n```text\n" + text + "\n```")
        self.assertIn(str(len(text.encode('utf-8'))), answer)
        self.assertIsNone(m._local_byte_answer("공백 제외 바이트 수 계산해줘\n```\n가 A\n```"))
        self.assertIsNone(m._local_byte_answer("위 글 바이트 수 계산해줘"))
        self.assertIsNone(m._local_byte_answer("본문을 1200바이트로 줄여줘\n```\n가\n```"))
        self.assertIsNone(m._local_byte_answer("각각 바이트 계산해줘\n```\n가\n```\n```\n나\n```"))

    async def test_batch_counter_exact_and_no_text_echo(self):
        tool = m._byte_tools()['count_text_bytes']['callable']
        texts = ['가 A\n🙂', 'a\t b', 'e\u0301']
        result = json.loads(await tool(texts, False))
        self.assertEqual(result['bytes'], [len(t.encode('utf-8')) for t in texts])
        self.assertEqual(json.loads(await tool(texts, True))['bytes'], [8, 2, 3])
        self.assertNotIn('가', json.dumps(result, ensure_ascii=False))

    async def route(self, prompt, **kwargs):
        pipe = m.Pipe()
        pipe.send_openai_responses_nonstreaming_request = AsyncMock(return_value=completed(json.dumps(decision())))
        body = m.ResponsesBody(model='gpt-6.2-auto', input=prompt)
        body = await pipe._route_auto_model_and_reasoning('gpt-6-luna', body, kwargs.pop('valves', m.Pipe.Valves()), public_alias='gpt-6.2-auto', **kwargs)
        return pipe, body

    async def test_length_route_precedes_school_route_and_hides_internal_field(self):
        pipe, body = await self.route('기존 세특을 1200바이트로 줄여줘')
        self.assertEqual((body.model, body.reasoning['effort'], body.byte_task), ('gpt-6-luna', 'low', 'adjust'))
        pipe.send_openai_responses_nonstreaming_request.assert_not_awaited()
        self.assertNotIn('byte_task', body.model_dump())

    async def test_new_records_still_sol(self):
        _, body = await self.route('세특을 새로 작성하고 1200바이트로 맞춰줘')
        self.assertEqual(body.model, 'gpt-6.2-sol')
        self.assertFalse(body.byte_task)
        self.assertEqual(m.Pipe.Valves().MAX_FUNCTION_CALL_LOOPS, 64)

    async def test_disable_and_attachment_exclusion(self):
        for kwargs in ({'valves': m.Pipe.Valves(BYTE_TASK_ECONOMY=False)}, {'allow_byte_task': False}, {'routing_hint': {'pages': 1}}):
            _, body = await self.route('기존 세특을 1200바이트로 줄여줘', **kwargs)
            self.assertFalse(body.byte_task)
        _, body = await self.route([{'role': 'user', 'content': [{'type': 'input_text', 'text': '바이트 수 계산해줘'}, {'type': 'input_image', 'image_url': 'data:image/png;base64,test'}]}])
        self.assertFalse(body.byte_task)

    async def test_full_pipeline_local_zero_api_and_normal_tool_restriction(self):
        for stream in (True, False):
            for local in (True, False):
                pipe = m.Pipe()
                pipe.send_openai_responses_nonstreaming_request = AsyncMock()
                pipe._run_streaming_loop = AsyncMock(return_value='answer')
                pipe._run_nonstreaming_loop = AsyncMock(return_value='answer')
                prompt = '바이트 수 계산해줘\n```text\n가 A\n```' if local else '기존 세특을 1200바이트로 줄여줘'
                body = {'model': 'openai_responses.gpt-6.2-auto', 'messages': [{'role': 'user', 'content': prompt}], 'stream': stream}
                result = await pipe._pipe_impl(body, {'id': 'u'}, None, AsyncMock(), None, {}, {})
                pipe.send_openai_responses_nonstreaming_request.assert_not_called()
                runner = pipe._run_streaming_loop if stream else pipe._run_nonstreaming_loop
                if local:
                    self.assertIn('5바이트', result)
                    runner.assert_not_called()
                else:
                    request = runner.call_args.args[0]
                    self.assertEqual([t['name'] for t in request.tools], ['count_text_bytes'])
                    self.assertEqual(request.model, 'gpt-6-luna')
                    self.assertFalse(request.parallel_tool_calls)

    async def run_budget(self, usage=100, settings=None, force_call=False, byte=True):
        pipe = m.Pipe()
        requests = []
        async def stream(body, **kwargs):
            requests.append(copy.deepcopy(body))
            n = len(requests)
            response = completed('verified result') if body.get('tool_choice') == 'none' and not force_call else {
                'status': 'completed', 'output': [{'type': 'function_call', 'id': f'f{n}', 'call_id': f'c{n}', 'name': 'count_text_bytes', 'arguments': '{"texts":["가"],"exclude_whitespace":false}'}]}
            if usage is not None:
                response['usage'] = {'input_tokens': 50, 'output_tokens': usage if usage != 'cap' else body['max_output_tokens'], 'output_tokens_details': {'reasoning_tokens': 10}}
            yield {'type': 'response.completed', 'response': response}
        pipe.send_openai_responses_streaming_request = stream
        body = m.ResponsesBody(model='gpt-6-luna', input='바이트 수 확인', byte_task='count' if byte else '', stream=True)
        emitter = AsyncMock()
        result = await pipe._run_streaming_loop(body, m.Pipe.Valves(PERSIST_TOOL_RESULTS=False, **(settings or {})), emitter, {}, m._byte_tools())
        return requests, result, emitter

    async def test_round_limit_reserves_tool_free_final(self):
        requests, result, _ = await self.run_budget()
        self.assertEqual(len(requests), 4)
        self.assertEqual(requests[-1]['tool_choice'], 'none')
        self.assertEqual(result, 'verified result')
        self.assertTrue(all('byte_task' not in r for r in requests))

    async def test_actual_budget_decreases_without_double_counting_reasoning(self):
        requests, _, _ = await self.run_budget(usage='cap', settings={'BYTE_TASK_OUTPUT_BUDGET': 6000})
        self.assertEqual([r['max_output_tokens'] for r in requests], [4096, 1904])
        self.assertEqual(requests[-1]['tool_choice'], 'none')

    async def test_missing_usage_conservatively_consumes_allowance(self):
        requests, _, _ = await self.run_budget(usage=None, settings={'BYTE_TASK_OUTPUT_BUDGET': 6000})
        self.assertEqual([r['max_output_tokens'] for r in requests], [4096, 1904])

    async def test_tool_call_after_final_limit_stops_visibly(self):
        requests, result, _ = await self.run_budget(force_call=True)
        self.assertEqual(len(requests), 4)
        self.assertIn('비용 한도', result)

    async def test_incomplete_preserves_usage_and_does_not_retry(self):
        pipe = m.Pipe()
        requests = []
        async def stream(body, **kwargs):
            requests.append(body)
            yield {'type': 'response.incomplete', 'response': {
                'incomplete_details': {'reason': 'max_output_tokens'},
                'usage': {'input_tokens': 100, 'output_tokens': 2048}}}
        pipe.send_openai_responses_streaming_request = stream
        emitter = AsyncMock()
        result = await pipe._run_streaming_loop(
            m.ResponsesBody(model='gpt-6-luna', input='바이트 확인', byte_task='count'),
            m.Pipe.Valves(BYTE_TASK_OUTPUT_BUDGET=2048), emitter)
        self.assertEqual(len(requests), 1)
        self.assertIn('max_output_tokens', result)
        reported = [call.args[0]['data'].get('usage') for call in emitter.call_args_list if call.args[0]['type'] == 'chat:completion']
        self.assertTrue(any(u and u['output_tokens'] == 2048 for u in reported))

    async def test_ordinary_task_not_capped_at_four(self):
        requests, _, _ = await self.run_budget(byte=False, settings={'MAX_FUNCTION_CALL_LOOPS': 6})
        self.assertEqual(len(requests), 6)
        self.assertTrue(all('max_output_tokens' not in r for r in requests))


if __name__ == '__main__':
    unittest.main()
